"""Where the pipeline keeps its state: Supabase (through its REST API), or memory for dry runs and tests."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

import httpx

log = logging.getLogger(__name__)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


class SupabaseError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Rest:
    """A small PostgREST client using the service-role key (bypasses row-level security)."""

    def __init__(self, url: str, key: str, client: httpx.Client | None = None):
        self.base = f"{url.rstrip('/')}/rest/v1"
        self.client = client or httpx.Client(timeout=60)
        self.headers = {"apikey": key, "Content-Type": "application/json"}
        if key.startswith("eyJ"):  # the legacy service_role key is a JWT; new sb_secret_ keys go in apikey only
            self.headers["Authorization"] = f"Bearer {key}"

    def request(self, method: str, path: str, *, params=None, body=None, prefer: str | None = None,
                headers: dict | None = None) -> httpx.Response:
        h = dict(self.headers)
        if prefer:
            h["Prefer"] = prefer
        if headers:
            h.update(headers)
        last: Exception | None = None
        for attempt in range(4):
            try:
                resp = self.client.request(method, f"{self.base}/{path}", params=params, json=body, headers=h)
            except httpx.TransportError as e:
                last = e
                time.sleep(2 ** attempt)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                last = SupabaseError(f"{resp.status_code} {resp.text[:300]}", resp.status_code)
                time.sleep(2 ** attempt)
                continue
            if resp.status_code >= 400:
                raise SupabaseError(f"{method} {path}: {resp.status_code} {resp.text[:500]}", resp.status_code)
            return resp
        raise SupabaseError(f"{method} {path} failed after retries: {last}")

    def get(self, table: str, params: dict) -> list[dict]:
        return self.request("GET", table, params=params).json()

    def count(self, table: str, params: dict) -> int:
        resp = self.request("GET", table, params={**params, "select": "id", "limit": "1"}, prefer="count=exact")
        total = resp.headers.get("content-range", "*/0").split("/")[-1]
        return int(total) if total.isdigit() else 0

    def post(self, table: str, rows: list[dict], *, on_conflict: str | None = None,
             ignore_duplicates: bool = False, upsert: bool = False) -> None:
        prefer = ["return=minimal"]
        if upsert:
            prefer.append("resolution=ignore-duplicates" if ignore_duplicates else "resolution=merge-duplicates")
        params = {"on_conflict": on_conflict} if on_conflict else None
        self.request("POST", table, params=params, body=rows, prefer=",".join(prefer))

    def patch(self, table: str, params: dict, values: dict) -> None:
        self.request("PATCH", table, params=params, body=values, prefer="return=minimal")

    def delete(self, table: str, params: dict) -> None:
        self.request("DELETE", table, params=params, prefer="return=minimal")

    def rpc(self, fn: str, args: dict) -> Any:
        resp = self.request("POST", f"rpc/{fn}", body=args)
        return resp.json() if resp.content else None


JOB_LLM_FIELDS = (
    "id,title,company,location,location_class,description,role_group,view,flags,filter_reasons,"
    "screening_steps,extra,content_hash,first_seen_at,posted_at,scored_by,best_source,notify_ok"
)


class SupabaseStore:
    def __init__(self, rest: Rest):
        self.rest = rest

    # sources
    def watermarks(self) -> dict[str, dict]:
        return {r["key"]: r for r in self.rest.get("source_watermarks", {"select": "*"})}

    def save_watermark(self, row: dict) -> None:
        self.rest.post("source_watermarks", [row], upsert=True, on_conflict="key")

    def log_run(self, row: dict) -> None:
        self.rest.post("source_runs", [row])

    # jobs
    def ingest(self, items: list[dict]) -> list[dict]:
        results: list[dict] = []
        for i in range(0, len(items), 100):
            results.extend(self.rest.rpc("ingest_jobs", {"items": items[i: i + 100]}) or [])
        return results

    def mark_feed_gone(self, feed_key: str, present_ids: list[str]) -> int:
        return int(self.rest.rpc("mark_feed_gone", {"p_feed_key": feed_key, "p_present": present_ids}) or 0)

    def maintenance(self) -> dict:
        return self.rest.rpc("run_maintenance", {}) or {}

    def update_job(self, job_id: int, fields: dict) -> None:
        self.rest.patch("jobs", {"id": f"eq.{job_id}"}, fields)

    def add_event(self, job_id: int, kind: str, detail: dict) -> None:
        self.rest.post("job_events", [{"job_id": job_id, "kind": kind, "detail": detail}])

    # companies
    def poll_companies(self) -> list[dict]:
        return self.rest.get("companies", {"select": "*", "poll_enabled": "is.true",
                                           "order": "last_polled_at.asc.nullsfirst"})

    def update_company(self, company_id: int, fields: dict) -> None:
        self.rest.patch("companies", {"id": f"eq.{company_id}"}, fields)

    def add_companies(self, rows: list[dict]) -> None:
        for i in range(0, len(rows), 200):
            self.rest.post("companies", rows[i: i + 200], upsert=True, on_conflict="name_key", ignore_duplicates=True)

    def companies_to_resolve(self, limit: int, stale_before: datetime) -> list[dict]:
        return self.rest.get("companies", {
            "select": "*",
            "or": f"(ats.is.null,and(ats.eq.unknown,last_resolved_at.lt.{iso(stale_before)}))",
            "order": "created_at.asc", "limit": str(limit)})

    # notifications
    def notify_candidates(self, since: datetime, min_score: float) -> list[dict]:
        return self.rest.get("jobs", {
            "select": "id,title,company,location,location_class,score,role_group,posted_at,first_seen_at",
            "view": "eq.main", "notify_ok": "is.true", "status": "eq.open",
            "score": f"gte.{min_score}", "first_seen_at": f"gte.{iso(since)}",
            "order": "score.desc", "limit": "50"})

    def notified_job_ids(self, since: datetime) -> set[int]:
        rows = self.rest.get("notifications", {"select": "job_id", "kind": "eq.top_match", "sent_at": f"gte.{iso(since)}"})
        return {r["job_id"] for r in rows if r.get("job_id") is not None}

    def record_notification(self, row: dict) -> None:
        try:
            self.rest.post("notifications", [row])
        except SupabaseError as e:
            if e.status != 409:
                raise

    def subscriptions(self, admins_only: bool = False) -> list[dict]:
        subs = self.rest.get("push_subscriptions", {"select": "*"})
        if admins_only:
            admins = {r["email"].lower() for r in self.rest.get("allowed_users", {"select": "email", "role": "eq.admin"})}
            subs = [s for s in subs if s["user_email"].lower() in admins]
        return subs

    def delete_subscription(self, endpoint: str) -> None:
        self.rest.delete("push_subscriptions", {"endpoint": f"eq.{endpoint}"})

    def new_main_jobs(self, since: datetime) -> list[dict]:
        return self.rest.get("jobs", {"select": "id,title,company,score,role_group", "view": "eq.main",
                                      "first_seen_at": f"gte.{iso(since)}", "order": "score.desc", "limit": "500"})

    # LLM
    def llm_calls_since(self, since: datetime) -> int:
        return self.rest.count("llm_calls", {"created_at": f"gte.{iso(since)}"})

    def jobs_for_llm(self, limit: int, since: datetime) -> list[dict]:
        return self.rest.get("jobs", {
            "select": JOB_LLM_FIELDS, "scored_by": "in.(rules,manual)", "view": "eq.main", "status": "eq.open",
            "description": "not.is.null", "first_seen_at": f"gte.{iso(since)}",
            "order": "score.desc.nullslast", "limit": str(limit)})

    def cache_get(self, content_hash: str, prompt_version: str, model: str) -> dict | None:
        rows = self.rest.get("llm_cache", {"select": "result", "content_hash": f"eq.{content_hash}",
                                           "prompt_version": f"eq.{prompt_version}", "model": f"eq.{model}"})
        return rows[0]["result"] if rows else None

    def cache_put(self, content_hash: str, prompt_version: str, model: str, result: dict) -> None:
        self.rest.post("llm_cache", [{"content_hash": content_hash, "prompt_version": prompt_version,
                                      "model": model, "result": result}],
                       upsert=True, on_conflict="content_hash,prompt_version,model")

    def log_llm_call(self, row: dict) -> None:
        self.rest.post("llm_calls", [row])


class MemoryStore:
    """Same interface, in memory: used by --dry-run and the tests."""

    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.links: set[tuple[int, str]] = set()
        self.wm: dict[str, dict] = {}
        self.runs: list[dict] = []
        self.companies: list[dict] = []
        self.notifications: list[dict] = []
        self.subs: list[dict] = []
        self.events: list[tuple[int, str, dict]] = []
        self.llm_log: list[dict] = []
        self.cache: dict[tuple, dict] = {}
        self.closed_feeds: list[tuple[str, list[str]]] = []
        self._next_id = 1

    def watermarks(self):
        return dict(self.wm)

    def save_watermark(self, row):
        self.wm[row["key"]] = {**self.wm.get(row["key"], {}), **row}

    def log_run(self, row):
        self.runs.append(row)

    def ingest(self, items):
        out = []
        for it in items:
            job = self.jobs.get(it["fingerprint"])
            if job is None:
                job = {**it, "id": self._next_id, "status": "open", "scored_by": "rules",
                       "first_seen_at": datetime.now(timezone.utc).isoformat()}
                self._next_id += 1
                self.jobs[it["fingerprint"]] = job
                outcome = "new"
            else:
                outcome = "seen"
                if it.get("content_hash") and job.get("content_hash") and job["content_hash"] != it["content_hash"]:
                    outcome = "updated"
                if it.get("content_hash"):
                    job.update({k: it[k] for k in ("description", "content_hash", "view", "flags", "filter_reasons", "score")})
            self.links.add((job["id"], it["url"]))
            out.append({"job_id": job["id"], "fingerprint": it["fingerprint"], "outcome": outcome})
        return out

    def mark_feed_gone(self, feed_key, present_ids):
        self.closed_feeds.append((feed_key, list(present_ids)))
        return 0

    def maintenance(self):
        return {"maybe_closed": 0, "trimmed": 0}

    def _job_by_id(self, job_id):
        return next((j for j in self.jobs.values() if j["id"] == job_id), None)

    def update_job(self, job_id, fields):
        job = self._job_by_id(job_id)
        if job:
            job.update(fields)

    def add_event(self, job_id, kind, detail):
        self.events.append((job_id, kind, detail))

    def poll_companies(self):
        return [c for c in self.companies if c.get("poll_enabled")]

    def update_company(self, company_id, fields):
        for c in self.companies:
            if c.get("id") == company_id:
                c.update(fields)

    def add_companies(self, rows):
        known = {c["name_key"] for c in self.companies}
        for r in rows:
            if r["name_key"] not in known:
                self.companies.append({"id": len(self.companies) + 1, "ats": None, **r})
                known.add(r["name_key"])

    def companies_to_resolve(self, limit, stale_before):
        return [c for c in self.companies if c.get("ats") is None][:limit]

    def notify_candidates(self, since, min_score):
        return sorted(
            (j for j in self.jobs.values()
             if j.get("view") == "main" and j.get("notify_ok") and (j.get("score") or 0) >= min_score),
            key=lambda j: -(j.get("score") or 0))

    def notified_job_ids(self, since):
        return {n["job_id"] for n in self.notifications if n.get("kind") == "top_match"}

    def record_notification(self, row):
        self.notifications.append(row)

    def subscriptions(self, admins_only=False):
        return list(self.subs)

    def delete_subscription(self, endpoint):
        self.subs = [s for s in self.subs if s["endpoint"] != endpoint]

    def new_main_jobs(self, since):
        return sorted((j for j in self.jobs.values() if j.get("view") == "main"), key=lambda j: -(j.get("score") or 0))

    def llm_calls_since(self, since):
        return len(self.llm_log)

    def jobs_for_llm(self, limit, since):
        rows = [j for j in self.jobs.values()
                if j.get("scored_by") in ("rules", "manual") and j.get("view") == "main" and j.get("description")]
        return sorted(rows, key=lambda j: -(j.get("score") or 0))[:limit]

    def cache_get(self, content_hash, prompt_version, model):
        return self.cache.get((content_hash, prompt_version, model))

    def cache_put(self, content_hash, prompt_version, model, result):
        self.cache[(content_hash, prompt_version, model)] = result

    def log_llm_call(self, row):
        self.llm_log.append(row)
