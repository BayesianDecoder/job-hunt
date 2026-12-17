-- Test-only stand-ins for the Supabase pieces a plain Postgres doesn't have.
-- Used by tests/test_sql.py. Never run this on Supabase.
do $$ begin create role anon nologin; exception when duplicate_object then null; end $$;
do $$ begin create role authenticated nologin; exception when duplicate_object then null; end $$;
do $$ begin create role service_role nologin bypassrls; exception when duplicate_object then null; end $$;

-- Supabase grants table and function access to these roles by default; row-level security
-- and explicit revokes then narrow it. Mimic that.
grant usage on schema public to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
alter default privileges in schema public grant all on functions to anon, authenticated, service_role;

create schema if not exists auth;
create or replace function auth.jwt() returns jsonb language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb
$$;
grant usage on schema auth to authenticated, anon, service_role;

do $$ begin create publication supabase_realtime; exception when duplicate_object then null; end $$;

create schema if not exists vault;
create table if not exists vault.decrypted_secrets (name text, decrypted_secret text);

create schema if not exists net;
create table if not exists net.calls (url text, body jsonb, headers jsonb);
create or replace function net.http_post(url text, body jsonb default '{}'::jsonb, params jsonb default '{}'::jsonb,
                                         headers jsonb default '{}'::jsonb, timeout_milliseconds int default 5000)
returns bigint language plpgsql as $$
begin
  insert into net.calls values (url, body, headers);
  return 1;
end $$;

create schema if not exists cron;
create table if not exists cron.jobs (jobname text primary key, schedule text, command text);
create or replace function cron.schedule(job_name text, schedule text, command text) returns bigint language plpgsql as $$
begin
  insert into cron.jobs values (job_name, schedule, command)
    on conflict (jobname) do update set schedule = excluded.schedule, command = excluded.command;
  return 1;
end $$;
create or replace function cron.unschedule(job_name text) returns boolean language plpgsql as $$
begin
  delete from cron.jobs where jobname = job_name;
  return true;
end $$;
