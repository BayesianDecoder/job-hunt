from datetime import timedelta
from types import SimpleNamespace

import pytest

from conftest import NOW
from jobhunt import pipeline, run
from jobhunt.db import MemoryStore
from jobhunt.models import FetchResult, RawJob
from jobhunt.watermarks import pause_hours, window_hours

SETTINGS = SimpleNamespace(vapid_private_key=None, vapid_subject="mailto:x@example.com", max_board_units_per_site=3,
                           gemini_api_key=None, google_alerts_feeds=(), tavily_api_key=None)


def ctx(profile, group="boards"):
    store = MemoryStore()
    return pipeline.Context(store=store, settings=SETTINGS, profile=profile, now=NOW, group=group)


def raw(title, company="Acme", source="linkedin", feed_key=None, job_id=None):
    return RawJob(source=source, title=title, company=company, url=f"https://example.com/{company}/{title}",
                  location="Bengaluru", description="Python, PyTorch, LLMs, RAG. Freshers welcome.",
                  posted_at=NOW - timedelta(hours=2), feed_key=feed_key, source_job_id=job_id)


def test_window_hours():
    assert window_hours(None, NOW, normal=2, backfill=120) == 120
    assert window_hours(NOW - timedelta(minutes=50), NOW, normal=2, backfill=120) == 2
    assert window_hours(NOW - timedelta(hours=5, minutes=10), NOW, normal=2, backfill=120) == 7
    assert window_hours(NOW - timedelta(days=30), NOW, normal=2, backfill=120) == 168
    assert [pause_hours(n) for n in range(1, 7)] == [0, 1, 2, 4, 8, 8]


def test_successful_unit_stores_jobs_and_moves_the_watermark(profile):
    c = ctx(profile)
    res = pipeline.run_unit(c, "board:linkedin:ai_ml:bengaluru",
                            lambda: FetchResult([raw("ML Engineer"), raw("Senior ML Engineer"), raw("AI Engineer", "Beta")]))
    assert res and c.totals["new"] == 2 and c.totals["dropped_senior"] == 1
    wm = c.store.wm["board:linkedin:ai_ml:bengaluru"]
    assert wm["consecutive_failures"] == 0 and wm["last_success_at"]
    assert c.store.runs[-1]["ok"] and c.store.runs[-1]["dropped_senior"] == 1
    assert set(c.discovered) == {"acme", "beta"}  # companies join the watchlist


def test_failures_back_off_and_alert_on_the_third(profile, monkeypatch):
    c = ctx(profile)
    alerts = []
    monkeypatch.setattr(pipeline.notify, "alert_admins", lambda *a: alerts.append(a[2:]))
    boom = lambda: FetchResult(error="403 blocked")  # noqa: E731
    pipeline.run_unit(c, "k", boom)
    assert c.store.wm["k"]["paused_until"] is None  # first failure: just retry next run
    pipeline.run_unit(c, "k", boom)
    assert c.store.wm["k"]["consecutive_failures"] == 2 and c.store.wm["k"]["paused_until"]
    c.watermarks["k"]["paused_until"] = None
    pipeline.run_unit(c, "k", boom)
    assert len(alerts) == 1 and c.totals["failed"] == 3


def test_paused_units_are_skipped(profile):
    c = ctx(profile)
    c.watermarks["k"] = {"paused_until": (NOW + timedelta(hours=1)).isoformat()}
    assert pipeline.run_unit(c, "k", lambda: pytest.fail("should not fetch")) is None
    assert c.totals["paused"] == 1


def test_exceptions_become_logged_failures(profile):
    c = ctx(profile)
    def explode():
        raise ValueError("bad json")
    pipeline.run_unit(c, "k", explode)
    assert c.store.runs[-1]["ok"] is False and "ValueError" in c.store.runs[-1]["error"]


def test_complete_feeds_report_present_ids(profile):
    c = ctx(profile, "fast")
    jobs = [raw("ML Engineer", feed_key="greenhouse:acme", job_id="1", source="greenhouse")]
    pipeline.run_unit(c, "careers:greenhouse:acme", lambda: FetchResult(jobs, complete=True))
    assert c.store.closed_feeds == [("greenhouse:acme", ["1"])]


def test_board_units_split_when_capped_and_rotate(profile):
    c = ctx(profile)
    units = run.board_units(c, only_site="linkedin")
    assert len(units) == len(profile.searches["jobspy"]["umbrella_queries"]) * 3
    key = "board:linkedin:ai_ml:bengaluru"
    c.watermarks[key] = {"capped": True, "last_success_at": (NOW - timedelta(hours=3)).isoformat()}
    split = [u for u in run.board_units(c, only_site="linkedin") if u["parent"] == key]
    assert len(split) == 6 and all(" OR " not in u["query"] for u in split)
    due = run.due_units(c, run.board_units(c), per_site=3)
    assert len(due) == 15 and [u["site"] for u in due[:5]] == ["linkedin", "naukri", "indeed", "glassdoor", "google"]
    c.watermarks[due[0]["key"]] = {"last_success_at": (NOW - timedelta(minutes=10)).isoformat()}
    assert due[0]["key"] not in {u["key"] for u in run.due_units(c, run.board_units(c), per_site=3)}


def test_seed_companies(profile):
    store = MemoryStore()
    assert run.seed_companies(store, profile) == sum(len(v) for v in profile.watchlist.values())
    assert {"name_key": "razorpay"}.items() <= next(c for c in store.companies if c["name"] == "Razorpay").items()
