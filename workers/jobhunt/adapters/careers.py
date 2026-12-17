"""Company careers pages through the public job feeds their own websites use.

Greenhouse, Lever and Ashby list every open role, so a posting that disappears has closed.
Workday is searched by keyword and isn't complete.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx

from ..models import FetchResult, RawJob
from ..normalize import html_to_text, parse_posted_text, to_utc
from .base import polite_pause, request_json


def greenhouse(client: httpx.Client, slug: str, company: str) -> FetchResult:
    data = request_json(client, f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
    jobs = []
    for j in data.get("jobs", []):
        offices = ", ".join(o.get("name", "") for o in j.get("offices") or [] if o.get("name"))
        location = (j.get("location") or {}).get("name") or offices
        url = j.get("absolute_url")
        if not url or not j.get("title"):
            continue
        jobs.append(RawJob(
            source="greenhouse", title=j["title"], company=company, url=url, apply_url=url,
            location=location, description=j.get("content"),
            posted_at=to_utc(j.get("first_published") or j.get("updated_at")),
            source_job_id=str(j.get("id")), feed_key=f"greenhouse:{slug}",
        ))
    return FetchResult(jobs, complete=True)


def lever(client: httpx.Client, slug: str, company: str) -> FetchResult:
    data = request_json(client, f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    jobs = []
    for p in data if isinstance(data, list) else []:
        cats = p.get("categories") or {}
        location = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        parts = [p.get("descriptionPlain") or html_to_text(p.get("description"))]
        for section in p.get("lists") or []:
            parts.append(f"{section.get('text', '')}\n{html_to_text(section.get('content', ''))}")
        parts.append(p.get("additionalPlain") or html_to_text(p.get("additional")))
        url = p.get("hostedUrl")
        if not url or not p.get("text"):
            continue
        jobs.append(RawJob(
            source="lever", title=p["text"], company=company, url=url, apply_url=p.get("applyUrl") or url,
            location=location, description="\n".join(x for x in parts if x),
            posted_at=to_utc(p.get("createdAt")), source_job_id=p.get("id"), feed_key=f"lever:{slug}",
            work_mode_hint=p.get("workplaceType"),
        ))
    return FetchResult(jobs, complete=True)


def ashby(client: httpx.Client, slug: str, company: str) -> FetchResult:
    data = request_json(client, f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
                        params={"includeCompensation": "false"})
    jobs = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False or not j.get("title"):
            continue
        locations = [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]
        url = j.get("jobUrl")
        if not url:
            continue
        jobs.append(RawJob(
            source="ashby", title=j["title"], company=company, url=url, apply_url=j.get("applyUrl") or url,
            location=", ".join(x for x in locations if x), description=j.get("descriptionPlain") or j.get("descriptionHtml"),
            posted_at=to_utc(j.get("publishedAt")), source_job_id=j.get("id"), feed_key=f"ashby:{slug}",
            is_remote=j.get("isRemote"), work_mode_hint=j.get("workplaceType"),
        ))
    return FetchResult(jobs, complete=True)


def workday(client: httpx.Client, host: str, tenant: str, site: str, company: str, terms: list[str],
            window_hours: int, now: datetime, max_pages: int = 5, max_details: int = 60) -> FetchResult:
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    found: dict[str, tuple[dict, datetime | None]] = {}
    cutoff = now - timedelta(hours=window_hours + 24)  # Workday dates are only to the day
    for term in terms:
        offset = 0
        for _ in range(max_pages):
            data = request_json(client, f"{base}/jobs", method="POST",
                                json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term})
            postings = data.get("jobPostings") or []
            for p in postings:
                posted = parse_posted_text(p.get("postedOn"), now)
                path = p.get("externalPath")
                if not path or path in found or (posted and posted < cutoff):
                    continue
                found[path] = (p, posted)
            if len(postings) < 20:
                break
            offset += 20
            polite_pause(0.5, 1.5)
    jobs = []
    for path, (p, posted) in list(found.items())[:max_details]:
        try:
            info = request_json(client, f"{base}{path}").get("jobPostingInfo") or {}
        except Exception:
            info = {}
        url = info.get("externalUrl") or f"https://{host}/{site}{path}"
        jobs.append(RawJob(
            source="workday", title=p.get("title") or info.get("title") or "", company=company, url=url, apply_url=url,
            location=p.get("locationsText") or info.get("location"), description=info.get("jobDescription"),
            posted_at=posted, source_job_id=path,
        ))
        polite_pause(0.3, 1.0)
    return FetchResult(jobs, complete=False)
