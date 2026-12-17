"""The shapes jobs take as they move through the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawJob:
    """A posting as a source gave it to us, before any matching."""

    source: str  # greenhouse, lever, ashby, workday, linkedin, naukri, indeed, glassdoor, google,
    # wellfound, linkedin_post, tavily, web
    title: str
    company: str
    url: str
    location: str | None = None
    description: str | None = None  # plain text, markdown or HTML
    posted_at: datetime | None = None
    apply_url: str | None = None
    source_job_id: str | None = None
    feed_key: str | None = None  # set when the source lists every open role (careers feeds)
    is_remote: bool | None = None
    work_mode_hint: str | None = None
    experience_hint: str | None = None  # e.g. Naukri "0-2 Yrs"
    india_context: bool = False  # the search itself was limited to India
    extra: dict = field(default_factory=dict)


@dataclass
class FetchResult:
    jobs: list[RawJob] = field(default_factory=list)
    complete: bool = False  # the feed lists every open role, so missing ones have closed
    capped: bool = False  # hit the result limit; split the search next time
    error: str | None = None
    note: str | None = None


@dataclass
class Assessment:
    """A job after the profile's rules: where it goes in the dashboard and how it ranks."""

    raw: RawJob
    fingerprint: str
    location_class: str
    work_mode: str
    description_text: str
    role_group: str | None = None
    view: str = "main"  # main, other, filtered
    drop_reason: str | None = None  # set for senior roles: never stored
    flags: list[str] = field(default_factory=list)
    filter_reasons: list[str] = field(default_factory=list)
    screening_steps: list[str] = field(default_factory=list)
    min_years: float | None = None
    rule_fit: float = 0.0
    score: float = 0.0
    notify_ok: bool = False
    content_hash: str | None = None
    weights: dict = field(default_factory=dict)  # role, location, freshness, penalty (LLM re-scoring reuses them)
    details: dict = field(default_factory=dict)  # cutoffs, skill hits, labels shown on the card

    @property
    def dropped(self) -> bool:
        return self.drop_reason is not None

    def to_item(self) -> dict:
        """The JSON the database's ingest_jobs function expects."""
        raw = self.raw
        return {
            "fingerprint": self.fingerprint,
            "source": raw.source,
            "url": raw.url,
            "apply_url": raw.apply_url or raw.url,
            "source_job_id": raw.source_job_id,
            "feed_key": raw.feed_key,
            "title": raw.title[:300],
            "company": (raw.company or "Unknown")[:200],
            "location": (raw.location or "")[:300] or None,
            "location_class": self.location_class,
            "work_mode": self.work_mode,
            "description": self.description_text[:20000] or None,
            "posted_at": raw.posted_at.isoformat() if raw.posted_at else None,
            "role_group": self.role_group,
            "view": self.view,
            "flags": sorted(set(self.flags)),
            "filter_reasons": self.filter_reasons,
            "screening_steps": sorted(set(self.screening_steps)),
            "min_years": self.min_years,
            "rule_fit": round(self.rule_fit, 1),
            "score": round(self.score, 1),
            "notify_ok": self.notify_ok,
            "content_hash": self.content_hash,
            "extra": {**raw.extra, **self.details, "weights": self.weights},
        }
