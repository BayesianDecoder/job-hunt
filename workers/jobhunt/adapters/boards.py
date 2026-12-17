"""LinkedIn, Naukri, Indeed, Glassdoor and Google Jobs through JobSpy, logged out.

Two passes keep the request count low: list pages first, then full descriptions only for
jobs whose title passes a quick check (LinkedIn and Naukri, where each description is a
separate page).
"""

from __future__ import annotations

import logging
import random
import re
import time
from typing import Callable

from jobspy import SCRAPER_MAPPING
from jobspy.model import Country, DescriptionFormat, ScraperInput, Site

from ..models import FetchResult, RawJob
from ..normalize import to_utc

log = logging.getLogger(__name__)

PLACES = {
    "bengaluru": {"label": "Bengaluru", "linkedin": "Bengaluru, Karnataka, India", "naukri": "Bengaluru",
                  "indeed": "Bengaluru, Karnataka", "glassdoor": "Bengaluru"},
    "chennai": {"label": "Chennai", "linkedin": "Chennai, Tamil Nadu, India", "naukri": "Chennai",
                "indeed": "Chennai, Tamil Nadu", "glassdoor": "Chennai"},
    "india": {"label": "India", "linkedin": "India", "naukri": None, "indeed": None, "glassdoor": "India"},
}
PLACE_FOR_LOCATION = {
    "Bengaluru, Karnataka, India": "bengaluru",
    "Chennai, Tamil Nadu, India": "chennai",
    "India": "india",
}
DETAIL_SITES = {"linkedin", "naukri"}
_OR = re.compile(r"\s+OR\s+")


def split_or_terms(query: str) -> list[str]:
    return [t.strip() for t in _OR.split(query) if t.strip()]


def google_phrase(query: str, place_label: str, hours: int) -> str:
    terms = " OR ".join(split_or_terms(query)[:4])
    when = "since yesterday" if hours <= 24 else "in the last 3 days" if hours <= 72 else "in the last week"
    return f"{terms} jobs in {place_label} {when}"


def _details(scraper, site: str, post) -> dict:
    fetch = getattr(scraper, "_fetch_details", None)  # JobSpy's own description fetcher (pinned version)
    if fetch is None:
        return {}
    raw_id = (post.id or "").split("-", 1)[-1]
    try:
        got = fetch(raw_id)
    except Exception as e:  # one bad page shouldn't sink the search
        log.debug("details failed for %s: %s", raw_id, e)
        return {}
    if site == "naukri":
        got = got[1] if got else {}
    fields = type(post).model_fields
    return {k: v for k, v in (got or {}).items() if k in fields and v not in (None, "", [])}


def _to_raw(post, site: str) -> RawJob:
    location = post.location.display_location() if post.location else None
    return RawJob(
        source=site,
        title=post.title,
        company=post.company or "Unknown",
        url=post.job_url,
        apply_url=post.job_url_direct or post.job_url,
        location=location,
        description=post.description,
        posted_at=to_utc(post.date_posted),
        source_job_id=post.id,
        is_remote=post.is_remote,
        work_mode_hint=post.work_from_home_type,
        experience_hint=post.experience_range,
        india_context=True,
        extra={"job_level": post.job_level} if post.job_level else {},
    )


def search(site: str, query: str, place: str, hours_old: int, results_wanted: int,
           title_ok: Callable[[str], bool], max_details: int = 40) -> FetchResult:
    s = Site(site)
    scraper = SCRAPER_MAPPING[s]()
    spot = PLACES[place]
    scraper_input = ScraperInput(
        site_name=[s],
        search_term=None if site == "google" else query,
        google_search_term=google_phrase(query, spot["label"], hours_old) if site == "google" else None,
        location=spot.get(site),
        country_indeed=Country.INDIA,
        results_wanted=results_wanted,
        hours_old=max(1, hours_old),
        fetch_description=site not in DETAIL_SITES,
        description_format=DescriptionFormat.MARKDOWN,
        verbose=0,
    )
    posts = scraper.scrape(scraper_input)
    error = getattr(scraper, "error", None)

    raws: list[RawJob] = []
    fetched_details = 0
    for post in posts:
        if site in DETAIL_SITES and not post.description and fetched_details < max_details and title_ok(post.title):
            update = _details(scraper, site, post)
            if update:
                post = post.model_copy(update=update)
            fetched_details += 1
            time.sleep(random.uniform(1.5, 3.5))
        raws.append(_to_raw(post, site))

    if not posts and error:
        return FetchResult(error=error)
    return FetchResult(raws, capped=len(posts) >= results_wanted, note=error)
