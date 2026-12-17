"""How a job's score is built: fit x role weight x location weight x freshness x penalties."""

from __future__ import annotations

from datetime import datetime

from .profile import Profile


def age_hours(posted_at: datetime | None, now: datetime) -> float:
    if posted_at is None:
        return 0.0
    return max(0.0, (now - posted_at).total_seconds() / 3600)


def freshness(profile: Profile, posted_at: datetime | None, now: datetime) -> float:
    hours = age_hours(posted_at, now)
    for max_hours, factor in profile.freshness:
        if hours <= max_hours:
            return factor
    return profile.freshness[-1][1]


def rule_fit(
    *,
    in_bucket: bool,
    ai_other: bool,
    core_hits: int,
    familiar_hits: int,
    fresher: bool,
    title_boost: bool,
    is_post: bool,
) -> float:
    """A 0-100 fit from the rules alone; the LLM replaces it when it reviews the job."""
    if is_post:
        base = 45.0 if (in_bucket or ai_other) else 30.0
    else:
        base = 55.0 if in_bucket else 50.0 if ai_other else 30.0
    fit = base + min(core_hits * 4.0, 32.0) + min(familiar_hits * 1.5, 8.0)
    if fresher:
        fit += 8.0
    if title_boost:
        fit += 5.0
    return min(fit, 100.0)


def combine(fit: float, weights: dict) -> float:
    return round(
        fit
        * weights.get("role", 1.0)
        * weights.get("location", 1.0)
        * weights.get("freshness", 1.0)
        * weights.get("penalty", 1.0),
        1,
    )
