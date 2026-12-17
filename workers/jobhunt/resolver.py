"""Find a company's careers feed by trying the public Greenhouse, Lever and Ashby addresses.

Greenhouse returns the board's company name, so a match is verified. Lever and Ashby don't,
so a match on the company's full name is "probable" and polled; a match on a shortened
name is kept for you to confirm on the Coverage page (not polled until then).
Workday sites can't be guessed: add them by hand (see the README).
"""

from __future__ import annotations

import difflib
import logging
from datetime import datetime

import httpx

from .adapters.base import SourceBlocked, polite_pause, request_json
from .normalize import norm_company, norm_key

log = logging.getLogger(__name__)


def slug_candidates(name: str) -> list[str]:
    words = norm_company(name).split()
    full = "".join(words)
    options = [full, "-".join(words), "".join(norm_key(name).split())]
    if len(words) > 1 and len(words[0]) >= 4:
        options.append(words[0])
    seen: list[str] = []
    for s in options:
        s = s.replace("+", "").replace("#", "")
        if s and s not in seen:
            seen.append(s)
    return seen


def _similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm_company(a), norm_company(b)).ratio()


def probe(client: httpx.Client, name: str) -> dict | None:
    candidates = slug_candidates(name)
    full_slugs = set(candidates[:3])
    for slug in candidates:
        try:
            meta = request_json(client, f"https://boards-api.greenhouse.io/v1/boards/{slug}", retries=0)
            if _similar(name, meta.get("name", "")) >= 0.6:
                return {"ats": "greenhouse", "ats_slug": slug, "confidence": "verified",
                        "careers_url": f"https://boards.greenhouse.io/{slug}", "poll_enabled": True}
        except SourceBlocked:
            raise
        except Exception:
            pass
        for ats, url, careers in (
            ("lever", f"https://api.lever.co/v0/postings/{slug}", f"https://jobs.lever.co/{slug}"),
            ("ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}", f"https://jobs.ashbyhq.com/{slug}"),
        ):
            try:
                data = request_json(client, url, params={"mode": "json"} if ats == "lever" else None, retries=0)
            except SourceBlocked:
                raise
            except Exception:
                continue
            if (ats == "lever" and isinstance(data, list)) or (ats == "ashby" and isinstance(data, dict) and "jobs" in data):
                confident = slug in full_slugs
                return {"ats": ats, "ats_slug": slug, "confidence": "probable", "careers_url": careers,
                        "poll_enabled": confident}
        polite_pause(0.3, 0.8)
    return None


def resolve_companies(store, client: httpx.Client, now: datetime, limit: int, stale_before: datetime) -> dict:
    found = missing = 0
    for company in store.companies_to_resolve(limit, stale_before):
        try:
            result = probe(client, company["name"])
        except SourceBlocked as e:
            log.warning("resolver blocked, stopping for now: %s", e)
            break
        fields = {"last_resolved_at": now.isoformat()}
        if result:
            fields.update(result)
            found += 1
        else:
            fields["ats"] = "unknown"
            missing += 1
        store.update_company(company["id"], fields)
    return {"found": found, "not_found": missing}
