-- 001_schema.sql: tables and pipeline functions for the job-hunt dashboard.
-- Run once in Supabase: SQL Editor -> paste -> Run. Safe to re-run.

create table if not exists public.allowed_users (
  email        text primary key,
  role         text not null default 'member' check (role in ('admin', 'member')),
  display_name text
);

create table if not exists public.app_settings (
  key   text primary key,
  value text not null
);

create table if not exists public.companies (
  id               bigint generated always as identity primary key,
  name             text not null,
  name_key         text not null unique,
  group_name       text,
  ats              text check (ats in ('greenhouse', 'lever', 'ashby', 'workday', 'unknown')),
  ats_slug         text,
  ats_host         text,
  ats_site         text,
  careers_url      text,
  confidence       text check (confidence in ('verified', 'probable', 'manual')),
  discovered_via   text not null default 'seed',
  poll_enabled     boolean not null default false,
  last_resolved_at timestamptz,
  last_polled_at   timestamptz,
  created_at       timestamptz not null default now()
);

create table if not exists public.jobs (
  id              bigint generated always as identity primary key,
  fingerprint     text not null unique,
  title           text not null,
  company         text not null,
  location        text,
  location_class  text not null default 'unknown',
  work_mode       text not null default 'unknown',
  description     text,
  posted_at       timestamptz,
  first_seen_at   timestamptz not null default now(),
  last_seen_at    timestamptz not null default now(),
  status          text not null default 'open' check (status in ('open', 'closed', 'maybe_closed')),
  apply_url       text,
  best_source     text,
  role_group      text,
  view            text not null default 'main' check (view in ('main', 'other', 'filtered')),
  flags           text[] not null default '{}',
  filter_reasons  text[] not null default '{}',
  screening_steps text[] not null default '{}',
  min_years       numeric,
  rule_fit        numeric,
  llm_fit         numeric,
  llm_reason      text,
  score           numeric,
  scored_by       text not null default 'rules' check (scored_by in ('rules', 'llm', 'manual')),
  notify_ok       boolean not null default false,
  content_hash    text,
  extra           jsonb not null default '{}'::jsonb,
  updated_at      timestamptz not null default now()
);
create index if not exists jobs_first_seen_idx on public.jobs (first_seen_at desc);
create index if not exists jobs_view_score_idx on public.jobs (view, score desc);
create index if not exists jobs_status_idx on public.jobs (status);

create table if not exists public.job_links (
  id            bigint generated always as identity primary key,
  job_id        bigint not null references public.jobs(id) on delete cascade,
  source        text not null,
  url           text not null,
  source_job_id text,
  feed_key      text,              -- set for complete careers feeds, e.g. greenhouse:razorpay
  first_seen_at timestamptz not null default now(),
  last_seen_at  timestamptz not null default now(),
  gone_at       timestamptz,
  unique (job_id, url)
);
create index if not exists job_links_url_idx on public.job_links (url);
create index if not exists job_links_feed_idx on public.job_links (feed_key) where feed_key is not null;

create table if not exists public.job_events (
  id         bigint generated always as identity primary key,
  job_id     bigint not null references public.jobs(id) on delete cascade,
  kind       text not null check (kind in ('new', 'updated', 'reopened', 'closed', 'maybe_closed', 'manual_add', 'llm_scored')),
  detail     jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists job_events_job_idx on public.job_events (job_id, created_at desc);

create table if not exists public.applications (
  job_id      bigint primary key references public.jobs(id) on delete cascade,
  status      text not null default 'shortlisted'
              check (status in ('shortlisted', 'claimed', 'applied', 'oa', 'interview', 'offer', 'rejected', 'skipped')),
  claimed_by  text,
  applied_by  text,
  applied_at  timestamptz,
  skip_reason text,
  notes       text,
  updated_by  text,
  updated_at  timestamptz not null default now()
);

create table if not exists public.job_seen (
  user_email text not null,
  job_id     bigint not null references public.jobs(id) on delete cascade,
  seen_at    timestamptz not null default now(),
  primary key (user_email, job_id)
);

create table if not exists public.source_watermarks (
  key                  text primary key,
  last_success_at      timestamptz,
  last_attempt_at      timestamptz,
  consecutive_failures int not null default 0,
  paused_until         timestamptz,
  capped               boolean not null default false,
  last_error           text
);

create table if not exists public.source_runs (
  id             bigint generated always as identity primary key,
  source         text not null,
  run_group      text not null,
  started_at     timestamptz not null default now(),
  finished_at    timestamptz,
  ok             boolean,
  fetched        int not null default 0,
  new_jobs       int not null default 0,
  updated_jobs   int not null default 0,
  dropped_senior int not null default 0,
  window_hours   int,
  error          text
);
create index if not exists source_runs_group_idx on public.source_runs (run_group, started_at desc);
create index if not exists source_runs_source_idx on public.source_runs (source, started_at desc);

create table if not exists public.push_subscriptions (
  endpoint   text primary key,
  user_email text not null,
  p256dh     text not null,
  auth       text not null,
  created_at timestamptz not null default now()
);

create table if not exists public.notifications (
  id         bigint generated always as identity primary key,
  job_id     bigint references public.jobs(id) on delete cascade,
  kind       text not null,
  title      text,
  body       text,
  recipients int not null default 0,
  sent_at    timestamptz not null default now()
);
create unique index if not exists notifications_job_kind_idx on public.notifications (job_id, kind) where job_id is not null;

create table if not exists public.misses (
  id          bigint generated always as identity primary key,
  job_id      bigint references public.jobs(id) on delete set null,
  url         text,
  detected_by text not null check (detected_by in ('manual', 'audit')),
  cause       text,
  created_at  timestamptz not null default now()
);

create table if not exists public.llm_calls (
  id             bigint generated always as identity primary key,
  job_id         bigint references public.jobs(id) on delete set null,
  model          text,
  prompt_version text,
  ok             boolean not null,
  latency_ms     int,
  input_tokens   int,
  output_tokens  int,
  error          text,
  created_at     timestamptz not null default now()
);
create index if not exists llm_calls_day_idx on public.llm_calls (created_at desc);

create table if not exists public.llm_cache (
  content_hash   text not null,
  prompt_version text not null,
  model          text not null,
  result         jsonb not null,
  created_at     timestamptz not null default now(),
  primary key (content_hash, prompt_version, model)
);

-- Which link is the best place to apply: the company's own form first.
create or replace function public.source_rank(src text)
returns int language sql immutable as $$
  select case src
    when 'greenhouse' then 1 when 'lever' then 1 when 'ashby' then 1 when 'workday' then 1
    when 'linkedin' then 2 when 'naukri' then 2 when 'indeed' then 2
    when 'glassdoor' then 3 when 'wellfound' then 3
    when 'google' then 4
    when 'linkedin_post' then 5 when 'tavily' then 5 when 'web' then 5
    when 'manual' then 6
    else 7 end
$$;

-- Insert or update a batch of jobs from the pipeline. Never deletes anything.
-- Returns one row per item: the job id and whether it was new, seen, updated or reopened.
create or replace function public.ingest_jobs(items jsonb)
returns table (job_id bigint, fingerprint text, outcome text)
language plpgsql security definer set search_path = public as $$
#variable_conflict use_column
declare
  it  jsonb;
  ex  record;
  jid bigint;
  oc  text;
  src text;
begin
  for it in select value from jsonb_array_elements(items) loop
    src := it->>'source';
    jid := null;

    select j.id, j.content_hash, j.status into ex
      from public.jobs j where j.fingerprint = it->>'fingerprint' for update;
    if found then
      jid := ex.id;
    else
      -- the same posting can arrive under a different fingerprint (e.g. a saved link)
      select l.job_id into jid from public.job_links l where l.url = it->>'url' limit 1;
      if jid is not null then
        select j.id, j.content_hash, j.status into ex from public.jobs j where j.id = jid for update;
      end if;
    end if;

    if jid is null then
      insert into public.jobs as j (
        fingerprint, title, company, location, location_class, work_mode, description, posted_at,
        apply_url, best_source, role_group, view, flags, filter_reasons, screening_steps,
        min_years, rule_fit, score, notify_ok, content_hash, extra)
      values (
        it->>'fingerprint', it->>'title', it->>'company', it->>'location',
        coalesce(it->>'location_class', 'unknown'), coalesce(it->>'work_mode', 'unknown'),
        it->>'description', (it->>'posted_at')::timestamptz,
        coalesce(it->>'apply_url', it->>'url'), src, it->>'role_group', coalesce(it->>'view', 'main'),
        array(select jsonb_array_elements_text(coalesce(it->'flags', '[]'::jsonb))),
        array(select jsonb_array_elements_text(coalesce(it->'filter_reasons', '[]'::jsonb))),
        array(select jsonb_array_elements_text(coalesce(it->'screening_steps', '[]'::jsonb))),
        (it->>'min_years')::numeric, (it->>'rule_fit')::numeric, (it->>'score')::numeric,
        coalesce((it->>'notify_ok')::boolean, false), it->>'content_hash',
        coalesce(it->'extra', '{}'::jsonb))
      returning j.id into jid;
      insert into public.job_events (job_id, kind, detail) values (jid, 'new', jsonb_build_object('source', src));
      oc := 'new';
    else
      oc := 'seen';
      if ex.status <> 'open' then
        update public.jobs set status = 'open', updated_at = now() where id = jid;
        insert into public.job_events (job_id, kind, detail) values (jid, 'reopened', jsonb_build_object('source', src));
        oc := 'reopened';
      end if;

      -- a full description arrived or changed: refresh the rule results
      if (it->>'content_hash') is not null and ex.content_hash is distinct from (it->>'content_hash') then
        update public.jobs set
          description     = it->>'description',
          content_hash    = it->>'content_hash',
          role_group      = coalesce(it->>'role_group', role_group),
          view            = coalesce(it->>'view', view),
          flags           = array(select jsonb_array_elements_text(coalesce(it->'flags', '[]'::jsonb))),
          filter_reasons  = array(select jsonb_array_elements_text(coalesce(it->'filter_reasons', '[]'::jsonb))),
          screening_steps = array(select jsonb_array_elements_text(coalesce(it->'screening_steps', '[]'::jsonb))),
          min_years       = (it->>'min_years')::numeric,
          rule_fit        = (it->>'rule_fit')::numeric,
          score           = (it->>'score')::numeric,
          scored_by       = case when scored_by = 'manual' then 'manual' else 'rules' end,
          notify_ok       = coalesce((it->>'notify_ok')::boolean, notify_ok),
          extra           = extra || coalesce(it->'extra', '{}'::jsonb),
          updated_at      = now()
        where id = jid;
        if ex.content_hash is not null then
          insert into public.job_events (job_id, kind, detail) values (jid, 'updated', jsonb_build_object('source', src));
          if oc = 'seen' then oc := 'updated'; end if;
        end if;
      end if;

      update public.jobs set
        last_seen_at = now(),
        apply_url    = case when public.source_rank(src) < public.source_rank(best_source)
                            then coalesce(it->>'apply_url', it->>'url') else apply_url end,
        best_source  = case when public.source_rank(src) < public.source_rank(best_source)
                            then src else best_source end,
        posted_at    = coalesce(posted_at, (it->>'posted_at')::timestamptz)
      where id = jid;
    end if;

    insert into public.job_links (job_id, source, url, source_job_id, feed_key)
      values (jid, src, it->>'url', it->>'source_job_id', it->>'feed_key')
      on conflict on constraint job_links_job_id_url_key
      do update set last_seen_at = now(), gone_at = null;

    job_id := jid;
    fingerprint := it->>'fingerprint';
    outcome := oc;
    return next;
  end loop;
end $$;

-- A complete careers feed was read: mark its missing postings gone, and close jobs
-- whose every careers link is gone. Returns how many jobs were closed.
create or replace function public.mark_feed_gone(p_feed_key text, p_present text[])
returns int language plpgsql security definer set search_path = public as $$
declare
  n int;
begin
  update public.job_links set gone_at = now()
   where feed_key = p_feed_key and gone_at is null and not (source_job_id = any(p_present));

  with closable as (
    select j.id from public.jobs j
     where j.status = 'open'
       and exists (select 1 from public.job_links l where l.job_id = j.id and l.feed_key = p_feed_key)
       and not exists (select 1 from public.job_links l
                        where l.job_id = j.id and l.feed_key is not null and l.gone_at is null)
  ), upd as (
    update public.jobs set status = 'closed', updated_at = now()
     where id in (select id from closable) returning id
  )
  insert into public.job_events (job_id, kind) select id, 'closed' from upd;
  get diagnostics n = row_count;
  return n;
end $$;

-- Housekeeping: flag old board-only jobs as maybe closed, and trim old descriptions
-- nobody acted on (keeps the free database small). Nothing is deleted.
create or replace function public.run_maintenance()
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  stale   int;
  trimmed int;
  pruned  int;
begin
  with s as (
    update public.jobs j set status = 'maybe_closed', updated_at = now()
     where j.status = 'open' and j.last_seen_at < now() - interval '21 days'
       and not exists (select 1 from public.job_links l
                        where l.job_id = j.id and l.feed_key is not null and l.gone_at is null)
    returning j.id
  )
  insert into public.job_events (job_id, kind) select id, 'maybe_closed' from s;
  get diagnostics stale = row_count;

  update public.jobs j set description = left(j.description, 600)
   where j.first_seen_at < now() - interval '14 days' and length(j.description) > 600
     and not exists (select 1 from public.applications a where a.job_id = j.id and a.status <> 'skipped');
  get diagnostics trimmed = row_count;

  -- Run logs grow by ~10,000 rows a day; two weeks is plenty for the Coverage page.
  delete from public.source_runs where started_at < now() - interval '14 days';
  get diagnostics pruned = row_count;
  delete from public.llm_calls where created_at < now() - interval '60 days';

  return jsonb_build_object('maybe_closed', stale, 'trimmed', trimmed, 'pruned_runs', pruned);
end $$;
