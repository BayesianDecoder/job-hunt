"""Database tests against a real Postgres: run with TEST_PG_DSN="host=... user=... dbname=postgres".

Each test gets a fresh database with stand-ins for Supabase's auth, cron, net and vault.
"""

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
DSN = os.environ.get("TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="set TEST_PG_DSN to run the database tests")

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    ROOT / "workers/tests/sql/stubs.sql",
    ROOT / "supabase/migrations/001_schema.sql",
    ROOT / "supabase/migrations/002_security.sql",
    ROOT / "supabase/migrations/003_watchdog.sql",
]


@pytest.fixture
def db():
    name = f"jh_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f'create database "{name}"')
    conn = psycopg.connect(psycopg.conninfo.make_conninfo(DSN, dbname=name), autocommit=True)
    for path in FILES:
        conn.execute(path.read_text(encoding="utf-8"))
    conn.execute("insert into public.allowed_users (email, role) values ('vijay@example.com', 'admin'), ('partner@example.com', 'member')")
    yield conn
    conn.close()
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute(f'drop database "{name}" with (force)')


def item(**over):
    base = {"fingerprint": "fp1", "source": "linkedin", "url": "https://www.linkedin.com/jobs/view/1",
            "title": "ML Engineer", "company": "Acme", "location": "Bengaluru", "location_class": "bengaluru",
            "work_mode": "onsite", "description": "x" * 300, "content_hash": "h1", "view": "main",
            "flags": ["fresher_friendly"], "filter_reasons": [], "screening_steps": ["online_assessment"],
            "rule_fit": 80, "score": 80, "notify_ok": True, "extra": {"weights": {"role": 1.0}}}
    base.update(over)
    return base


def ingest(conn, *items):
    return conn.execute("select job_id, fingerprint, outcome from public.ingest_jobs(%s::jsonb)",
                        [json.dumps(list(items))]).fetchall()


def as_user(conn, email):
    conn.execute("set role authenticated")
    conn.execute("select set_config('request.jwt.claims', %s, false)", [json.dumps({"email": email})])


def as_admin(conn):
    conn.execute("reset role")


def test_ingest_new_seen_updated_reopened(db):
    (jid, _, outcome), = ingest(db, item())
    assert outcome == "new"
    assert ingest(db, item())[0][2] == "seen"
    assert ingest(db, item(content_hash="h2", description="y" * 300))[0][2] == "updated"
    db.execute("update public.jobs set status = 'closed' where id = %s", [jid])
    assert ingest(db, item(content_hash="h2"))[0][2] == "reopened"
    kinds = [r[0] for r in db.execute("select kind from public.job_events where job_id = %s order by id", [jid])]
    assert kinds == ["new", "updated", "reopened"]
    flags, steps = db.execute("select flags, screening_steps from public.jobs where id = %s", [jid]).fetchone()
    assert flags == ["fresher_friendly"] and steps == ["online_assessment"]


def test_best_apply_link_prefers_company_site(db):
    (jid, _, _), = ingest(db, item())
    ingest(db, item(source="greenhouse", url="https://boards.greenhouse.io/acme/jobs/9"))
    ingest(db, item(source="google", url="https://google.com/search?q=job"))
    apply_url, best = db.execute("select apply_url, best_source from public.jobs where id = %s", [jid]).fetchone()
    assert (apply_url, best) == ("https://boards.greenhouse.io/acme/jobs/9", "greenhouse")
    assert db.execute("select count(*) from public.job_links where job_id = %s", [jid]).fetchone()[0] == 3


def test_saved_link_is_matched_by_url_and_logged_as_a_miss(db):
    as_user(db, "partner@example.com")
    jid = db.execute("select public.add_manual_job('https://www.linkedin.com/jobs/view/1', 'AI Engineer', 'Acme', 'pasted text')").fetchone()[0]
    again = db.execute("select public.add_manual_job('https://www.linkedin.com/jobs/view/1')").fetchone()[0]
    as_admin(db)
    assert again == jid
    assert db.execute("select count(*) from public.misses").fetchone()[0] == 1
    (matched, _, outcome), = ingest(db, item(fingerprint="different"))
    assert matched == jid and outcome != "new"


def test_complete_feed_closes_missing_jobs(db):
    (j1, _, _), = ingest(db, item(fingerprint="a", source="greenhouse", url="u1", source_job_id="1", feed_key="greenhouse:acme"))
    (j2, _, _), = ingest(db, item(fingerprint="b", source="greenhouse", url="u2", source_job_id="2", feed_key="greenhouse:acme"))
    closed = db.execute("select public.mark_feed_gone('greenhouse:acme', array['1'])").fetchone()[0]
    assert closed == 1
    statuses = dict(db.execute("select id, status from public.jobs").fetchall())
    assert statuses == {j1: "open", j2: "closed"}
    assert ingest(db, item(fingerprint="b", source="greenhouse", url="u2", source_job_id="2", feed_key="greenhouse:acme"))[0][2] == "reopened"


def test_only_allowed_people_see_anything(db):
    ingest(db, item())
    as_user(db, "vijay@example.com")
    assert db.execute("select count(*) from public.feed").fetchone()[0] == 1
    as_user(db, "stranger@example.com")
    assert db.execute("select count(*) from public.feed").fetchone()[0] == 0
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute("select public.add_manual_job('https://x')")
    as_admin(db)
    db.execute("set role authenticated")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute("select * from public.ingest_jobs('[]'::jsonb)")
    as_admin(db)
    db.execute("set role anon")
    assert db.execute("select count(*) from public.jobs").fetchone()[0] == 0
    as_admin(db)


def test_seen_and_applications_per_person(db):
    (jid, _, _), = ingest(db, item())
    as_user(db, "vijay@example.com")
    db.execute("insert into public.job_seen (user_email, job_id) values ('vijay@example.com', %s)", [jid])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute("insert into public.job_seen (user_email, job_id) values ('partner@example.com', %s)", [jid])
    as_user(db, "vijay@example.com")
    db.execute("insert into public.applications (job_id, status, claimed_by) values (%s, 'claimed', 'partner@example.com')", [jid])
    assert db.execute("select seen, app_status, claimed_by from public.feed").fetchone() == (True, "claimed", "partner@example.com")
    as_user(db, "partner@example.com")
    assert db.execute("select seen from public.feed").fetchone() == (False,)
    as_admin(db)


def test_maintenance(db):
    (jid, _, _), = ingest(db, item())
    old = datetime.now(timezone.utc) - timedelta(days=30)
    db.execute("update public.jobs set last_seen_at = %s, first_seen_at = %s, description = %s where id = %s",
               [old, old, "z" * 2000, jid])
    db.execute("insert into public.source_runs (source, run_group, started_at) values ('x', 'fast', %s), ('x', 'fast', now())", [old])
    assert db.execute("select public.run_maintenance()").fetchone()[0] == {"maybe_closed": 1, "trimmed": 1, "pruned_runs": 1}
    status, length = db.execute("select status, length(description) from public.jobs where id = %s", [jid]).fetchone()
    assert (status, length) == ("maybe_closed", 600)
    assert db.execute("select count(*) from public.source_runs").fetchone()[0] == 1


def tab_ids(conn, tab, **args):
    sql = "select id from public.feed_page(%s" + "".join(f", {k} => %s" for k in args) + ")"
    return [r[0] for r in conn.execute(sql, [tab, *args.values()])]


def test_tabs_counts_and_mark_all_seen(db):
    (top, _, _), = ingest(db, item(fingerprint="top", url="u-top", score=88, location_class="chennai"))
    (low, _, _), = ingest(db, item(fingerprint="low", url="u-low", score=60, title="Data Analyst", company="Bee"))
    (other, _, _), = ingest(db, item(fingerprint="oth", url="u-oth", view="other", title="QA Engineer"))
    (filt, _, _), = ingest(db, item(fingerprint="fil", url="u-fil", view="filtered", filter_reasons=["CGPA cutoff 8"]))
    db.execute("insert into public.applications (job_id, status) values (%s, 'applied')", [low])

    as_user(db, "vijay@example.com")
    counts = db.execute("select public.feed_counts()").fetchone()[0]
    assert counts == {"new": 2, "top": 1, "all": 2, "shortlist": 0, "applied": 1, "other": 1, "filtered": 1}
    assert tab_ids(db, "top") == [top]
    assert tab_ids(db, "other") == [other] and tab_ids(db, "filtered") == [filt]
    assert set(tab_ids(db, "all")) == {top, low}
    assert tab_ids(db, "all", p_search="bee") == [low]
    assert tab_ids(db, "all", p_place="chennai") == [top]
    assert tab_ids(db, "all", p_sort="score") == [top, low]
    assert tab_ids(db, "applied", p_app="applied") == [low] and tab_ids(db, "applied", p_app="oa") == []

    assert db.execute("select public.mark_all_seen()").fetchone()[0] == 2
    assert db.execute("select public.feed_counts() ->> 'new'").fetchone()[0] == "0"
    as_user(db, "partner@example.com")  # seen is per person
    assert db.execute("select public.feed_counts() ->> 'new'").fetchone()[0] == "2"
    as_user(db, "stranger@example.com")
    assert db.execute("select public.feed_counts() ->> 'all'").fetchone()[0] == "0"
    assert db.execute("select public.mark_all_seen()").fetchone()[0] == 0
    as_admin(db)
    db.execute("set role anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute("select public.feed_counts()")
    as_admin(db)


def test_health_and_coverage(db):
    ingest(db, item())
    db.execute("""insert into public.source_runs (source, run_group, started_at, finished_at, ok, fetched, new_jobs, dropped_senior, error)
                  values ('board:linkedin:ml:bengaluru', 'boards', now(), now(), true, 40, 3, 12, null),
                         ('board:linkedin:ml:chennai', 'boards', now(), now(), false, 0, 0, 0, 'HTTP 429'),
                         ('careers:greenhouse:acme', 'fast', now(), now(), true, 5, 1, 0, null)""")
    db.execute("insert into public.source_watermarks (key, consecutive_failures, last_error) values ('board:linkedin:ml:chennai', 3, 'HTTP 429')")
    db.execute("insert into public.companies (name, name_key, ats, poll_enabled) values ('Acme', 'acme', 'greenhouse', true), ('Bee', 'bee', null, false)")
    as_user(db, "vijay@example.com")
    health = db.execute("select public.health()").fetchone()[0]
    assert health["failing"] == 1 and set(health["groups"]) == {"boards", "fast"}
    report = db.execute("select public.coverage_report()").fetchone()[0]
    by_family = {s["family"]: s for s in report["sources"]}
    assert by_family["board:linkedin"]["runs"] == 2 and by_family["board:linkedin"]["failed"] == 1
    assert by_family["board:linkedin"]["dropped_senior"] == 12 and by_family["board:linkedin"]["last_error"] == "HTTP 429"
    assert by_family["careers:greenhouse"]["new_jobs"] == 1
    assert report["problems"][0]["key"] == "board:linkedin:ml:chennai"
    assert report["companies"] == {"total": 2, "with_feed": 1, "by_ats": {"greenhouse": 1, "not_checked": 1}}
    assert report["jobs"]["main"] == 1 and report["jobs"]["found_24h"] == 1
    as_admin(db)


def test_watchdog_restarts_late_workflows_once(db):
    db.execute("insert into vault.decrypted_secrets values ('github_token', 't0ken')")
    db.execute("insert into public.app_settings values ('github_repo', 'vijay/job-hunt-agent')")
    db.execute("insert into public.source_runs (source, run_group, started_at) values ('x', 'fast', now())")
    db.execute("select public.watchdog_check()")
    urls = [r[0] for r in db.execute("select url from net.calls order by url")]
    assert urls == [
        "https://api.github.com/repos/vijay/job-hunt-agent/actions/workflows/poll-boards.yml/dispatches",
        "https://api.github.com/repos/vijay/job-hunt-agent/actions/workflows/poll-slow.yml/dispatches",
    ]
    db.execute("select public.watchdog_check()")
    assert db.execute("select count(*) from net.calls").fetchone()[0] == 2
    assert db.execute("select schedule from cron.jobs where jobname = 'job-hunt-watchdog'").fetchone() == ("*/10 * * * *",)
