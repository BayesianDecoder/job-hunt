-- 002_security.sql: who can see what, the dashboard's feed view, saved links, live updates.
-- Only emails in allowed_users can read or change anything. The pipeline uses the
-- service-role key, which bypasses these rules. Safe to re-run.

create or replace function public.current_email()
returns text language sql stable as $$
  select lower(coalesce(auth.jwt() ->> 'email', ''))
$$;

create or replace function public.is_allowed()
returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.allowed_users u where lower(u.email) = public.current_email())
$$;

create or replace function public.is_admin()
returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.allowed_users u
                  where lower(u.email) = public.current_email() and u.role = 'admin')
$$;

alter table public.allowed_users      enable row level security;
alter table public.app_settings       enable row level security;
alter table public.companies          enable row level security;
alter table public.jobs               enable row level security;
alter table public.job_links          enable row level security;
alter table public.job_events         enable row level security;
alter table public.applications       enable row level security;
alter table public.job_seen           enable row level security;
alter table public.source_watermarks  enable row level security;
alter table public.source_runs        enable row level security;
alter table public.push_subscriptions enable row level security;
alter table public.notifications      enable row level security;
alter table public.misses             enable row level security;
alter table public.llm_calls          enable row level security;
alter table public.llm_cache          enable row level security;

drop policy if exists allowed_read on public.allowed_users;
create policy allowed_read on public.allowed_users for select to authenticated using (public.is_allowed());

drop policy if exists companies_read on public.companies;
create policy companies_read on public.companies for select to authenticated using (public.is_allowed());
drop policy if exists companies_admin on public.companies;
create policy companies_admin on public.companies for all to authenticated
  using (public.is_admin()) with check (public.is_admin());

drop policy if exists jobs_read on public.jobs;
create policy jobs_read on public.jobs for select to authenticated using (public.is_allowed());

drop policy if exists links_read on public.job_links;
create policy links_read on public.job_links for select to authenticated using (public.is_allowed());

drop policy if exists events_read on public.job_events;
create policy events_read on public.job_events for select to authenticated using (public.is_allowed());

drop policy if exists apps_all on public.applications;
create policy apps_all on public.applications for all to authenticated
  using (public.is_allowed()) with check (public.is_allowed());

drop policy if exists seen_own on public.job_seen;
create policy seen_own on public.job_seen for all to authenticated
  using (public.is_allowed() and user_email = public.current_email())
  with check (public.is_allowed() and user_email = public.current_email());

drop policy if exists push_own on public.push_subscriptions;
create policy push_own on public.push_subscriptions for all to authenticated
  using (public.is_allowed() and user_email = public.current_email())
  with check (public.is_allowed() and user_email = public.current_email());

drop policy if exists runs_read on public.source_runs;
create policy runs_read on public.source_runs for select to authenticated using (public.is_allowed());

drop policy if exists watermarks_read on public.source_watermarks;
create policy watermarks_read on public.source_watermarks for select to authenticated using (public.is_allowed());

drop policy if exists notifications_read on public.notifications;
create policy notifications_read on public.notifications for select to authenticated using (public.is_allowed());

drop policy if exists misses_read on public.misses;
create policy misses_read on public.misses for select to authenticated using (public.is_allowed());

drop policy if exists llm_calls_read on public.llm_calls;
create policy llm_calls_read on public.llm_calls for select to authenticated using (public.is_allowed());
-- app_settings and llm_cache: no policies, so only the pipeline can use them.

-- What the dashboard lists: each job with its application status, whether *you* have
-- seen it, and every place it was found (best place to apply first).
create or replace view public.feed with (security_invoker = true) as
select
  j.id, j.title, j.company, j.location, j.location_class, j.work_mode, j.posted_at,
  j.first_seen_at, j.last_seen_at, j.status, j.apply_url, j.best_source, j.role_group,
  j.view, j.flags, j.filter_reasons, j.screening_steps, j.min_years, j.score, j.scored_by,
  j.llm_fit, j.llm_reason, j.notify_ok, j.extra,
  a.status as app_status, a.claimed_by, a.applied_by, a.applied_at, a.skip_reason, a.notes as app_notes,
  exists (select 1 from public.job_seen s
           where s.job_id = j.id and s.user_email = public.current_email()) as seen,
  (select coalesce(jsonb_agg(jsonb_build_object('source', l.source, 'url', l.url)
                             order by public.source_rank(l.source), l.first_seen_at), '[]'::jsonb)
     from public.job_links l where l.job_id = j.id) as links,
  coalesce(j.posted_at, j.first_seen_at) as listed_at,
  nullif(j.extra ->> 'deadline', '') as deadline,
  a.updated_at as app_updated_at
from public.jobs j
left join public.applications a on a.job_id = j.id;

grant select on public.feed to authenticated;

-- The dashboard's tabs, defined once here and used for both the lists and their counts.
create or replace function public.in_tab(p_tab text, p_view text, p_status text, p_seen boolean,
                                         p_app text, p_score numeric)
returns boolean language sql immutable as $$
  select coalesce(case p_tab
    when 'new'       then p_view = 'main' and p_status <> 'closed' and not p_seen
                          and coalesce(p_app, '') <> 'skipped'
    when 'top'       then p_view = 'main' and p_status <> 'closed' and p_score >= 75
                          and coalesce(p_app, 'shortlisted') in ('shortlisted', 'claimed')
    when 'all'       then p_view = 'main' and p_status <> 'closed'
    when 'shortlist' then p_app in ('shortlisted', 'claimed')
    when 'applied'   then p_app in ('applied', 'oa', 'interview', 'offer', 'rejected')
    when 'other'     then p_view = 'other' and p_status <> 'closed'
    when 'filtered'  then p_view = 'filtered'
  end, false)
$$;

-- One page of a tab. place: bengaluru, chennai, remote, hybrid or elsewhere.
-- sort: newest, score, deadline or activity.
create or replace function public.feed_page(
  p_tab text, p_search text default null, p_place text default null, p_sort text default 'newest',
  p_app text default null, p_offset int default 0, p_limit int default 50)
returns setof public.feed language sql stable set search_path = public as $$
  select f.* from public.feed f
   where public.in_tab(p_tab, f.view, f.status, f.seen, f.app_status, f.score)
     and (coalesce(trim(p_search), '') = ''
          or strpos(lower(f.title || ' ' || f.company), lower(trim(p_search))) > 0)
     and (coalesce(p_place, '') = ''
          or (p_place = 'bengaluru' and f.location_class in ('bengaluru', 'pan_india_incl'))
          or (p_place = 'chennai'   and f.location_class in ('chennai', 'pan_india_incl'))
          or (p_place = 'remote'    and (f.work_mode = 'remote' or f.location_class in ('remote_india', 'remote_global')))
          or (p_place = 'hybrid'    and f.work_mode = 'hybrid')
          or (p_place = 'elsewhere' and f.location_class in ('other_india', 'india_unspecified', 'unknown')))
     and (p_app is null or f.app_status = p_app)
   order by
     case when p_sort = 'score' then f.score end desc nulls last,
     case when p_sort = 'deadline' then f.deadline end asc nulls last,
     case when p_sort = 'activity' then f.app_updated_at end desc nulls last,
     f.listed_at desc, f.id desc
   offset greatest(p_offset, 0) limit least(greatest(p_limit, 1), 200)
$$;

create or replace function public.feed_counts()
returns jsonb language sql stable set search_path = public as $$
  select jsonb_build_object(
    'new',       count(*) filter (where public.in_tab('new', view, status, seen, app_status, score)),
    'top',       count(*) filter (where public.in_tab('top', view, status, seen, app_status, score)),
    'all',       count(*) filter (where public.in_tab('all', view, status, seen, app_status, score)),
    'shortlist', count(*) filter (where public.in_tab('shortlist', view, status, seen, app_status, score)),
    'applied',   count(*) filter (where public.in_tab('applied', view, status, seen, app_status, score)),
    'other',     count(*) filter (where public.in_tab('other', view, status, seen, app_status, score)),
    'filtered',  count(*) filter (where public.in_tab('filtered', view, status, seen, app_status, score)))
  from public.feed
$$;

-- Everything in your New tab counts as seen (by you only).
create or replace function public.mark_all_seen()
returns int language sql volatile set search_path = public as $$
  with added as (
    insert into public.job_seen (user_email, job_id)
    select public.current_email(), f.id from public.feed f
     where public.in_tab('new', f.view, f.status, f.seen, f.app_status, f.score)
    on conflict do nothing
    returning 1)
  select count(*)::int from added
$$;

-- The one-line health check at the top of every page.
create or replace function public.health()
returns jsonb language sql stable set search_path = public as $$
  select jsonb_build_object(
    'last_check', (select max(finished_at) from public.source_runs
                    where started_at > now() - interval '2 days'),
    'groups', (select coalesce(jsonb_object_agg(run_group, last_run), '{}'::jsonb)
                 from (select run_group, max(started_at) as last_run from public.source_runs
                        where started_at > now() - interval '7 days' group by run_group) g),
    'failing', (select count(*) from public.source_watermarks
                 where consecutive_failures >= 3 or paused_until > now()))
$$;

-- The Coverage page: is every source running, and what has it found?
create or replace function public.coverage_report()
returns jsonb language sql stable set search_path = public as $$
  with runs as (
    select case when split_part(source, ':', 1) in ('careers', 'board')
                then split_part(source, ':', 1) || ':' || split_part(source, ':', 2)
                else split_part(source, ':', 1) end as family, r.*
      from public.source_runs r
     where r.started_at > now() - interval '24 hours'
  ), families as (
    select family,
           count(*) as runs,
           count(*) filter (where ok is false) as failed,
           coalesce(sum(fetched), 0) as fetched,
           coalesce(sum(new_jobs), 0) as new_jobs,
           coalesce(sum(dropped_senior), 0) as dropped_senior,
           max(finished_at) filter (where ok) as last_ok,
           (array_agg(error order by started_at desc) filter (where ok is false))[1] as last_error
      from runs group by family
  )
  select jsonb_build_object(
    'generated_at', now(),
    'groups', public.health() -> 'groups',
    'sources', (select coalesce(jsonb_agg(to_jsonb(f) order by f.family), '[]'::jsonb) from families f),
    'problems', (select coalesce(jsonb_agg(jsonb_build_object(
                    'key', w.key, 'failures', w.consecutive_failures, 'paused_until', w.paused_until,
                    'last_error', w.last_error, 'last_success_at', w.last_success_at)
                    order by w.consecutive_failures desc, w.key), '[]'::jsonb)
                   from public.source_watermarks w
                  where w.consecutive_failures > 0 or w.paused_until > now()),
    'companies', (select jsonb_build_object(
                    'total', count(*),
                    'with_feed', count(*) filter (where poll_enabled),
                    'by_ats', (select coalesce(jsonb_object_agg(k, n), '{}'::jsonb)
                                 from (select coalesce(ats, 'not_checked') as k, count(*) as n
                                         from public.companies group by 1) x))
                   from public.companies),
    'jobs', (select jsonb_build_object(
               'main', count(*) filter (where view = 'main' and status <> 'closed'),
               'other', count(*) filter (where view = 'other' and status <> 'closed'),
               'filtered', count(*) filter (where view = 'filtered'),
               'closed', count(*) filter (where status = 'closed'),
               'found_24h', count(*) filter (where first_seen_at > now() - interval '24 hours'))
             from public.jobs),
    'misses', (select coalesce(jsonb_agg(jsonb_build_object(
                  'job_id', m.job_id, 'url', m.url, 'title', j.title, 'company', j.company,
                  'created_at', m.created_at) order by m.created_at desc), '[]'::jsonb)
                 from (select * from public.misses order by created_at desc limit 20) m
                 left join public.jobs j on j.id = m.job_id),
    'notifications_24h', (select count(*) from public.notifications
                           where sent_at > now() - interval '24 hours'),
    'llm_24h', (select jsonb_build_object('calls', count(*), 'failed', count(*) filter (where not ok))
                  from public.llm_calls where created_at > now() - interval '24 hours'))
$$;

revoke execute on function public.feed_page(text, text, text, text, text, int, int) from public, anon;
revoke execute on function public.feed_counts() from public, anon;
revoke execute on function public.mark_all_seen() from public, anon;
revoke execute on function public.health() from public, anon;
revoke execute on function public.coverage_report() from public, anon;
grant execute on function public.feed_page(text, text, text, text, text, int, int) to authenticated;
grant execute on function public.feed_counts() to authenticated;
grant execute on function public.mark_all_seen() to authenticated;
grant execute on function public.health() to authenticated;
grant execute on function public.coverage_report() to authenticated;

-- Save a job by hand (the dashboard's Add job box and the phone share sheet).
-- A link the system didn't already have is logged as a miss, so the gap can be fixed.
create or replace function public.add_manual_job(
  p_url text, p_title text default null, p_company text default null, p_text text default null)
returns bigint language plpgsql security definer set search_path = public as $$
declare
  jid   bigint;
  known bigint;
  who   text := public.current_email();
begin
  if not public.is_allowed() then
    raise exception 'not allowed';
  end if;
  if coalesce(trim(p_url), '') = '' then
    raise exception 'a link is required';
  end if;

  select l.job_id into known from public.job_links l where l.url = trim(p_url) limit 1;
  if known is not null then
    insert into public.job_events (job_id, kind, detail)
      values (known, 'manual_add', jsonb_build_object('known', true, 'by', who));
    return known;
  end if;

  insert into public.jobs (fingerprint, title, company, description, apply_url, best_source, view,
                           flags, scored_by, extra)
  values ('manual:' || md5(trim(p_url)),
          coalesce(nullif(trim(p_title), ''), 'Saved link'),
          coalesce(nullif(trim(p_company), ''), 'Company not set'),
          nullif(trim(p_text), ''), trim(p_url), 'manual', 'main',
          array['saved_by_hand'], 'manual',
          jsonb_build_object('added_by', who))
  on conflict (fingerprint) do update set last_seen_at = now()
  returning id into jid;

  insert into public.job_links (job_id, source, url) values (jid, 'manual', trim(p_url))
    on conflict on constraint job_links_job_id_url_key do nothing;
  insert into public.job_events (job_id, kind, detail)
    values (jid, 'manual_add', jsonb_build_object('known', false, 'by', who));
  insert into public.misses (job_id, url, detected_by) values (jid, trim(p_url), 'manual');
  return jid;
end $$;

-- Function permissions: only the pipeline (service role) may ingest or close jobs.
revoke execute on function public.ingest_jobs(jsonb) from public, anon, authenticated;
revoke execute on function public.mark_feed_gone(text, text[]) from public, anon, authenticated;
revoke execute on function public.run_maintenance() from public, anon, authenticated;
grant execute on function public.ingest_jobs(jsonb) to service_role;
grant execute on function public.mark_feed_gone(text, text[]) to service_role;
grant execute on function public.run_maintenance() to service_role;

revoke execute on function public.add_manual_job(text, text, text, text) from public, anon;
grant execute on function public.add_manual_job(text, text, text, text) to authenticated;

-- Live updates on the dashboard.
do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    begin
      alter publication supabase_realtime add table public.jobs;
    exception when duplicate_object then null;
    end;
    begin
      alter publication supabase_realtime add table public.applications;
    exception when duplicate_object then null;
    end;
  end if;
end $$;
