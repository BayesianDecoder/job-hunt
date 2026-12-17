"""Phone and laptop notifications through Web Push (free; sent straight from the pipeline)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta

from pywebpush import WebPushException, webpush

from .db import parse_ts

log = logging.getLogger(__name__)

PLACE_NAMES = {
    "bengaluru": "Bengaluru", "chennai": "Chennai", "remote_india": "Remote (India)",
    "remote_global": "Remote", "pan_india_incl": "Multiple cities", "india_unspecified": "India",
    "other_india": "Other city", "outside_india": "Outside India", "unknown": "Location not stated",
}


def _push(sub: dict, payload: dict, settings) -> str:
    try:
        webpush(
            subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
            data=json.dumps(payload),
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": settings.vapid_subject},
            ttl=6 * 3600,
            timeout=15,
        )
        return "ok"
    except WebPushException as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status in (404, 410):
            return "gone"  # the browser unsubscribed; forget this device
        log.warning("push failed (%s): %s", status, e)
        return "error"
    except Exception as e:
        log.warning("push failed: %s", e)
        return "error"


def broadcast(store, settings, payload: dict, admins_only: bool = False) -> int:
    if not settings.vapid_private_key:
        return 0
    sent = 0
    for sub in store.subscriptions(admins_only=admins_only):
        result = _push(sub, payload, settings)
        if result == "ok":
            sent += 1
        elif result == "gone":
            store.delete_subscription(sub["endpoint"])
    return sent


def notify_top_matches(store, settings, profile, now: datetime, cap: int = 15) -> int:
    """One notification per strong, fresh match (score >= 75, posted within 24 h). Never twice."""
    since = now - timedelta(hours=36)
    already = store.notified_job_ids(now - timedelta(hours=72))
    count = 0
    for job in store.notify_candidates(since, profile.notify_min):
        if job["id"] in already:
            continue
        posted = parse_ts(job.get("posted_at")) or parse_ts(job.get("first_seen_at"))
        if posted and (now - posted).total_seconds() > profile.notify_max_age_h * 3600:
            continue
        title = f"{job['title']} · {job['company']}"
        body = f"Score {round(float(job.get('score') or 0))} · {PLACE_NAMES.get(job.get('location_class'), job.get('location') or '')}"
        payload = {
            "title": title, "body": body, "url": f"/?job={job['id']}", "tag": f"job-{job['id']}", "jobId": job["id"],
            "actions": [{"action": "shortlist", "title": "Shortlist"}, {"action": "skip", "title": "Skip"}],
        }
        recipients = broadcast(store, settings, payload)
        store.record_notification({"job_id": job["id"], "kind": "top_match", "title": title, "body": body,
                                   "recipients": recipients})
        count += 1
        if count >= cap:
            break
    return count


def send_summary(store, settings, now: datetime) -> dict:
    jobs = store.new_main_jobs(now - timedelta(hours=24))
    if jobs:
        title = f"{len(jobs)} new match{'es' if len(jobs) != 1 else ''} today"
        body = " · ".join(f"{j['title']} ({j['company']})" for j in jobs[:3])
    else:
        title = "No new matches today"
        body = "If that looks wrong, check the Coverage page."
    sent = broadcast(store, settings, {"title": title, "body": body, "url": "/", "tag": "daily-summary"})
    store.record_notification({"job_id": None, "kind": "summary", "title": title, "body": body, "recipients": sent})
    return {"jobs": len(jobs), "recipients": sent}


def alert_admins(store, settings, title: str, body: str) -> int:
    sent = broadcast(store, settings, {"title": title, "body": body, "url": "/coverage/", "tag": "source-health"},
                     admins_only=True)
    store.record_notification({"job_id": None, "kind": "source_alert", "title": title, "body": body, "recipients": sent})
    return sent
