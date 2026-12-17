"""Gemini reviews the best-ranked jobs: a 0-100 fit, a two-line reason, and the eligibility
details the regex rules can miss. Runs on the free tier: a daily budget, a pause between
calls, and a cache so the same description is never sent twice. No grades or contact
details are ever put in a prompt.
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta

from pydantic import BaseModel, Field

from .normalize import sha1
from .scoring import combine

log = logging.getLogger(__name__)

PROMPT_VERSION = "triage-v1"
POST_LIKE = {"linkedin_post", "web", "tavily", "manual", "wellfound"}


class Triage(BaseModel):
    fit: int = Field(ge=0, le=100, description="0-100 fit for this candidate, following the rubric")
    reason: str = Field(description="Two short lines: why it fits, and the main gap")
    is_entry_level: bool = Field(description="Open to freshers / new graduates (0-1 years)")
    min_years_required: float | None = Field(default=None, description="Minimum years of experience required, if stated")
    batches: list[int] = Field(default_factory=list, description="Graduation years explicitly allowed, if stated")
    branch_restricted_to_cs: bool = Field(default=False, description="Only CS/IT/ECE or circuit branches may apply")
    cgpa_cutoff: float | None = Field(default=None, description="Minimum CGPA out of 10, if stated")
    percent_cutoff: float | None = Field(default=None, description="Minimum percentage in 10th/12th, if stated")
    immediate_joiner: bool = Field(default=False, description="Must join immediately or within a few weeks")
    service_bond: bool = Field(default=False, description="Mentions a service bond or agreement")
    phd_required: bool = Field(default=False, description="A PhD is required (not just preferred)")
    screening_steps: list[str] = Field(default_factory=list, description="e.g. online_assessment, coding_test, interview_rounds")
    how_to_apply: str | None = Field(default=None, description="For posts: the email, form link, DM or comment instruction")
    company: str | None = Field(default=None, description="The hiring company, if the title doesn't name it")
    role_title: str | None = Field(default=None, description="The role being hired for, for posts")
    application_deadline: str | None = Field(default=None, description="YYYY-MM-DD, if a deadline is stated")


def build_prompt(job: dict, profile) -> str:
    text = (job.get("description") or "")[:6000]
    return f"""You screen job postings for one candidate. Reply with JSON only.

Candidate:
{profile.summary}
- A fresher: graduating in 2027, available full-time from mid-2027. Integrated dual degree
  (counts as B.Tech + M.Tech), Mechanical Engineering with a minor in AI.
- Target role groups: {", ".join(profile.group_names)}.
- Locations: Bengaluru, Chennai, or remote in India. Hybrid is fine.

Scoring rubric:
{profile.rubric}

Fill eligibility fields only when the posting states them; otherwise leave them empty or null.

Job:
Title: {job.get("title")}
Company: {job.get("company")}
Location: {job.get("location") or "not stated"}
Found on: {job.get("best_source")}
Text:
{text}
"""


def _json_text(text: str) -> str:
    m = re.search(r"\{.*\}", text or "", re.S)
    return m.group(0) if m else (text or "{}")


def call_gemini(client, model: str, prompt: str) -> tuple[Triage, dict]:
    from google.genai import types

    base = {"temperature": 0.2, "response_mime_type": "application/json", "max_output_tokens": 1024}
    try:
        resp = client.models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(**base, response_json_schema=Triage.model_json_schema()))
    except Exception as e:
        if "schema" not in str(e).lower():
            raise
        resp = client.models.generate_content(
            model=model, contents=prompt + "\nJSON schema:\n" + json.dumps(Triage.model_json_schema()),
            config=types.GenerateContentConfig(**base))
    triage = Triage.model_validate_json(_json_text(resp.text))
    usage = getattr(resp, "usage_metadata", None)
    return triage, {
        "input_tokens": getattr(usage, "prompt_token_count", None),
        "output_tokens": getattr(usage, "candidates_token_count", None),
    }


def apply_triage(job: dict, t: Triage, profile) -> dict:
    """The LLM's verdict turned into the job's new score, flags and dashboard view."""
    extra = dict(job.get("extra") or {})
    weights = dict(extra.get("weights") or {})
    for key in ("role", "location", "freshness", "penalty"):
        weights.setdefault(key, 1.0)
    flags = set(job.get("flags") or [])
    reasons = list(job.get("filter_reasons") or [])
    penalty = float(weights["penalty"])

    def add_reason(text: str) -> None:
        if text not in reasons:
            reasons.append(text)

    if t.min_years_required is not None:
        if t.min_years_required >= profile.drop_min_years:
            add_reason(f"Needs {t.min_years_required:g}+ years")
        elif t.min_years_required >= 1 and "asks_1_year" not in flags:
            flags.add("asks_1_year")
            penalty *= dict(profile.downrank_years).get(1.0, 0.8)
    if t.phd_required:
        add_reason("PhD required")
    batches = set(t.batches)
    if batches and not (batches & profile.batch_keep) and batches <= profile.batch_filter_only:
        add_reason(f"Only for {', '.join(str(y) for y in sorted(batches))} batch")
    if t.branch_restricted_to_cs and "branch_cs_only" not in flags:
        flags.add("branch_cs_only")
        penalty *= profile.branch_penalty
    if t.cgpa_cutoff and t.cgpa_cutoff > profile.match_cgpa:
        add_reason(f"CGPA cutoff {t.cgpa_cutoff:g}")
    if t.percent_cutoff and t.percent_cutoff > profile.match_pct_school:
        add_reason(f"Needs {t.percent_cutoff:g}% in 10th/12th")
    if t.immediate_joiner and "immediate_joiner" not in flags:
        flags.add("immediate_joiner")
        penalty *= profile.immediate_penalty
    if t.service_bond:
        flags.add("service_bond")
    if not t.is_entry_level:
        flags.add("may_not_be_entry_level")

    weights["penalty"] = round(penalty, 4)
    extra.update({"weights": weights, "how_to_apply": t.how_to_apply, "deadline": t.application_deadline,
                  "prompt_version": PROMPT_VERSION})
    fields = {
        "llm_fit": t.fit,
        "llm_reason": t.reason[:500],
        "score": combine(t.fit, weights),
        "scored_by": "llm",
        "flags": sorted(flags),
        "filter_reasons": reasons,
        "screening_steps": sorted(set(job.get("screening_steps") or []) | {s for s in t.screening_steps if s}),
        "extra": extra,
        "view": "filtered" if reasons else job.get("view") or "main",
    }
    company = job.get("company") or ""
    if t.company and (company.startswith("(") or company in ("Unknown", "Company not set")):
        fields["company"] = t.company[:200]
    title_low = (job.get("title") or "").lower()
    vague_title = title_low.startswith(("saved link", "linkedin post")) or " on linkedin" in title_low
    if t.role_title and job.get("best_source") in POST_LIKE and vague_title:
        fields["title"] = t.role_title[:300]
    return fields


def llm_pass(store, settings, profile, now: datetime, limit: int | None = None, pause_seconds: float = 4.5) -> dict:
    if not settings.gemini_api_key:
        return {"skipped": "no GEMINI_API_KEY"}
    used = store.llm_calls_since(now - timedelta(hours=24))
    room = settings.llm_daily_budget - used
    count = min(limit or settings.llm_per_run, room)
    if count <= 0:
        return {"skipped": "daily LLM budget used"}
    jobs = store.jobs_for_llm(count, now - timedelta(days=7))
    if not jobs:
        return {"scored": 0}

    from google import genai

    client = genai.Client(api_key=settings.gemini_api_key)
    model = settings.gemini_model
    scored = cached = failed = 0
    for job in jobs:
        key = job.get("content_hash") or sha1(job.get("description") or "")
        hit = store.cache_get(key, PROMPT_VERSION, model)
        if hit:
            triage = Triage.model_validate(hit)
            cached += 1
        else:
            started = time.monotonic()
            try:
                triage, usage = call_gemini(client, model, build_prompt(job, profile))
            except Exception as e:
                failed += 1
                message = f"{type(e).__name__}: {e}"[:500]
                store.log_llm_call({"job_id": job["id"], "model": model, "prompt_version": PROMPT_VERSION, "ok": False,
                                    "latency_ms": int((time.monotonic() - started) * 1000), "error": message})
                if "429" in message or "RESOURCE_EXHAUSTED" in message:
                    log.warning("Gemini quota reached; stopping this pass")
                    break
                continue
            store.log_llm_call({"job_id": job["id"], "model": model, "prompt_version": PROMPT_VERSION, "ok": True,
                                "latency_ms": int((time.monotonic() - started) * 1000), **usage})
            store.cache_put(key, PROMPT_VERSION, model, triage.model_dump())
            time.sleep(pause_seconds)  # stay under the free tier's requests-per-minute
        store.update_job(job["id"], apply_triage(job, triage, profile))
        store.add_event(job["id"], "llm_scored", {"fit": triage.fit, "model": model, "prompt_version": PROMPT_VERSION})
        scored += 1
    return {"scored": scored, "cached": cached, "failed": failed}
