"""Search-index discovery: Google Alerts RSS feeds and Tavily.

These read search results (title, link, snippet) only; they never load Wellfound or
LinkedIn pages themselves. They catch LinkedIn recruiter posts and Wellfound jobs.
"""

from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, urlparse

import feedparser
import httpx

from ..models import FetchResult, RawJob
from ..normalize import to_utc
from .base import request_json

_TAGS = re.compile(r"<[^>]+>")
_LINKEDIN_JOB = re.compile(r"^(?P<company>.+?) hiring (?P<title>.+?) in (?P<loc>.+?)(?:\s*\|\s*LinkedIn.*)?$")
_WELLFOUND = re.compile(r"^(?P<title>.+?) at (?P<company>.+?)(?:\s+[•·|–-]\s+(?P<loc>[^|]+?))?$")


def strip_tags(value: str | None) -> str:
    return " ".join(html.unescape(_TAGS.sub(" ", value or "")).split())


def real_url(link: str) -> str:
    """Google Alerts wraps links as google.com/url?...&url=<real link>."""
    query = parse_qs(urlparse(link).query)
    return query.get("url", [link])[0]


def to_raw(url: str, title: str, snippet: str, published) -> RawJob | None:
    if not url:
        return None
    parsed = urlparse(url)
    host, path = parsed.netloc.lower(), parsed.path
    posted = to_utc(published)
    if "linkedin.com" in host and ("/posts/" in path or "/feed/update" in path):
        return RawJob(source="linkedin_post", title=title or "LinkedIn post", company="(from a LinkedIn post)",
                      url=url, description=snippet, posted_at=posted, india_context=True)
    if "linkedin.com" in host and "/jobs/view" in path:
        m = _LINKEDIN_JOB.match(title or "")
        if m:
            return RawJob(source="linkedin", title=m["title"], company=m["company"], url=url, location=m["loc"],
                          description=snippet, posted_at=posted, india_context=True)
        return RawJob(source="linkedin", title=title or "LinkedIn job", company="Unknown", url=url,
                      description=snippet, posted_at=posted, india_context=True)
    if "wellfound.com" in host:
        if "/jobs" not in path and "/company/" not in path:
            return None
        clean = re.sub(r"\s*\|\s*Wellfound.*$", "", title or "").strip()
        m = _WELLFOUND.match(clean)
        if m:
            return RawJob(source="wellfound", title=m["title"], company=m["company"], url=url, location=m["loc"],
                          description=snippet, posted_at=posted, india_context=True)
        return RawJob(source="wellfound", title=clean or "Wellfound job", company="Unknown", url=url,
                      description=snippet, posted_at=posted, india_context=True)
    return RawJob(source="web", title=title or url, company="(from a web search)", url=url,
                  description=snippet, posted_at=posted, india_context=True)


def google_alerts(client: httpx.Client, feed_url: str) -> FetchResult:
    resp = client.get(feed_url)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)
    jobs = []
    for entry in feed.entries:
        content = entry.get("content") or []
        snippet = strip_tags(entry.get("summary") or (content[0].get("value") if content else ""))
        raw = to_raw(real_url(entry.get("link", "")), strip_tags(entry.get("title")), snippet,
                     entry.get("published") or entry.get("updated"))
        if raw:
            jobs.append(raw)
    return FetchResult(jobs)


def tavily(client: httpx.Client, api_key: str, query: str, include_domains: list[str], time_range: str) -> FetchResult:
    data = request_json(
        client, "https://api.tavily.com/search", method="POST",
        json={"query": query, "include_domains": include_domains, "time_range": time_range,
              "max_results": 20, "search_depth": "basic", "topic": "general"},
        headers={"Authorization": f"Bearer {api_key}"},
    )
    jobs = []
    for r in data.get("results", []):
        raw = to_raw(r.get("url", ""), r.get("title", ""), r.get("content", ""), r.get("published_date"))
        if raw:
            jobs.append(raw)
    return FetchResult(jobs)
