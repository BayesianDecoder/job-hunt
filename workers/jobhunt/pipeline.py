"""Runs each source as a 'unit': fetch since its last success, match, store, log, back off on failure."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import notify
from .db import parse_ts
from .models import FetchResult
from .normalize import norm_company
from .rules import assess_all
from .watermarks import pause_hours

log = logging.getLogger(__name__)

BOARD_SOURCES = {"linkedin", "naukri", "indeed", "glassdoor", "google", "wellfound"}
JUNK_COMPANIES = {"unknown", "confidential", "company not set", "", "stealth startup", "hiring"}


@dataclass
class Context:
    store: object
    settings: object
    profile: object
    now: datetime
    group: str
    watermarks: dict = field(default_factory=dict)
    discovered: dict = field(default_factory=dict)
    totals: dict = field(default_factory=lambda: {
        "units": 0, "ok": 0, "failed": 0, "paused": 0, "fetched": 0, "new": 0, "updated": 0,
        "dropped_senior": 0, "closed": 0})


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_paused(watermark: dict | None, now: datetime) -> bool:
    until = parse_ts((watermark or {}).get("paused_until"))
    return bool(until and until > now)


def run_unit(ctx: Context, key: str, fetch: Callable[[], FetchResult], window: int | None = None) -> FetchResult | None:
    wm = ctx.watermarks.get(key) or {}
    if is_paused(wm, ctx.now):
        ctx.totals["paused"] += 1
        return None
    ctx.totals["units"] += 1
    started = datetime.now(timezone.utc)
    try:
        result = fetch()
    except Exception as e:  # any adapter failure becomes a logged, backed-off failure
        result = FetchResult(error=f"{type(e).__name__}: {e}"[:500])
    run = {"source": key, "run_group": ctx.group, "started_at": started.isoformat(), "window_hours": window}

    if result.error and not result.jobs:
        failures = int(wm.get("consecutive_failures") or 0) + 1
        pause = pause_hours(failures)
        row = {"key": key, "last_attempt_at": started.isoformat(), "consecutive_failures": failures,
               "paused_until": (ctx.now + timedelta(hours=pause)).isoformat() if pause else None,
               "last_error": result.error[:500]}
        ctx.store.save_watermark(row)
        ctx.watermarks[key] = {**wm, **row}
        ctx.store.log_run({**run, "finished_at": _now_iso(), "ok": False, "error": result.error[:1000]})
        ctx.totals["failed"] += 1
        log.warning("%s failed (%d in a row): %s", key, failures, result.error)
        if failures == 3:
            notify.alert_admins(ctx.store, ctx.settings, "A job source stopped working", f"{key}: {result.error[:140]}")
        return result

    assessed, dropped = assess_all(result.jobs, ctx.profile, ctx.now)
    outcomes = ctx.store.ingest([a.to_item() for a in assessed]) if assessed else []
    new = sum(1 for o in outcomes if o.get("outcome") == "new")
    updated = sum(1 for o in outcomes if o.get("outcome") in ("updated", "reopened"))

    closed = 0
    if result.complete and result.jobs:
        for feed_key in {j.feed_key for j in result.jobs if j.feed_key}:
            present = [j.source_job_id for j in result.jobs if j.feed_key == feed_key and j.source_job_id]
            closed += ctx.store.mark_feed_gone(feed_key, present)

    for a in assessed:  # every company seen in the main feed joins the watchlist
        if a.view == "main" and a.raw.source in BOARD_SOURCES:
            name_key = norm_company(a.raw.company)
            if name_key not in JUNK_COMPANIES and not a.raw.company.startswith("("):
                ctx.discovered.setdefault(name_key, a.raw.company.strip())

    row = {"key": key, "last_success_at": started.isoformat(), "last_attempt_at": started.isoformat(),
           "consecutive_failures": 0, "paused_until": None, "capped": bool(result.capped),
           "last_error": (result.note or None) and result.note[:500]}
    ctx.store.save_watermark(row)
    ctx.watermarks[key] = {**wm, **row}
    ctx.store.log_run({**run, "finished_at": _now_iso(), "ok": True, "fetched": len(result.jobs), "new_jobs": new,
                       "updated_jobs": updated, "dropped_senior": dropped,
                       "error": result.note[:1000] if result.note else None})
    t = ctx.totals
    t["ok"] += 1
    t["fetched"] += len(result.jobs)
    t["new"] += new
    t["updated"] += updated
    t["dropped_senior"] += dropped
    t["closed"] += closed
    log.info("%s: %d fetched, %d new, %d updated, %d senior dropped%s", key, len(result.jobs), new, updated, dropped,
             " (capped)" if result.capped else "")
    return result


def save_discovered_companies(ctx: Context) -> int:
    rows = [{"name": name, "name_key": key, "discovered_via": "board"} for key, name in ctx.discovered.items()]
    if rows:
        ctx.store.add_companies(rows)
    return len(rows)
