-- 003_watchdog.sql (optional but recommended): a backup scheduler inside Supabase.
-- Every 10 minutes it checks that each GitHub Actions run group actually ran. If one is
-- late, it starts that workflow itself through GitHub's API. This also covers GitHub
-- switching off schedules in repos that go quiet.
--
-- Before running this file:
--   1. Create a fine-grained GitHub token for this one repo with "Actions: Read and write".
--   2. In the SQL editor run:  select vault.create_secret('<your token>', 'github_token');
--   3. And:  insert into public.app_settings values ('github_repo', '<owner>/<repo>')
--              on conflict (key) do update set value = excluded.value;

do $$
begin
  create extension if not exists pg_cron;
  create extension if not exists pg_net;
exception when others then
  raise notice 'Enable pg_cron and pg_net under Database -> Extensions, then re-run this file (%).', sqlerrm;
end $$;

create table if not exists public.watchdog_log (
  id          bigint generated always as identity primary key,
  run_group   text not null,
  workflow    text not null,
  started_at  timestamptz not null default now()
);
alter table public.watchdog_log enable row level security;

create or replace function public.watchdog_check()
returns void language plpgsql security definer set search_path = public as $$
declare
  tok  text;
  repo text;
  g    record;
  last_run   timestamptz;
  last_kick  timestamptz;
begin
  select s.decrypted_secret into tok from vault.decrypted_secrets s where s.name = 'github_token' limit 1;
  select a.value into repo from public.app_settings a where a.key = 'github_repo';
  if tok is null or repo is null then
    return;
  end if;

  for g in
    select * from (values
      ('fast',   'poll-fast.yml',   interval '35 minutes'),
      ('boards', 'poll-boards.yml', interval '100 minutes'),
      ('slow',   'poll-slow.yml',   interval '4 hours')
    ) as t(run_group, workflow, max_age)
  loop
    select max(r.started_at) into last_run from public.source_runs r where r.run_group = g.run_group;
    select max(w.started_at) into last_kick from public.watchdog_log w where w.run_group = g.run_group;
    if coalesce(last_run, 'epoch'::timestamptz) < now() - g.max_age
       and coalesce(last_kick, 'epoch'::timestamptz) < now() - g.max_age then
      perform net.http_post(
        url     := format('https://api.github.com/repos/%s/actions/workflows/%s/dispatches', repo, g.workflow),
        body    := jsonb_build_object('ref', 'main'),
        headers := jsonb_build_object(
          'Authorization', 'Bearer ' || tok,
          'Accept', 'application/vnd.github+json',
          'X-GitHub-Api-Version', '2022-11-28',
          'User-Agent', 'job-hunt-watchdog',
          'Content-Type', 'application/json'));
      insert into public.watchdog_log (run_group, workflow) values (g.run_group, g.workflow);
    end if;
  end loop;
end $$;

revoke execute on function public.watchdog_check() from public, anon, authenticated;

do $$
begin
  perform cron.unschedule('job-hunt-watchdog');
exception when others then null;
end $$;
select cron.schedule('job-hunt-watchdog', '*/10 * * * *', 'select public.watchdog_check()');
