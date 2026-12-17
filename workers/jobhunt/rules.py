"""The profile's rules: is it a fresher role, which group, which dashboard view, how it ranks.

Senior roles are dropped (never stored). Everything else is kept: rules only label jobs and
move them between the main feed, "Other roles" and the "Filtered" tab, with the reason.
"""

from __future__ import annotations

import re
from datetime import datetime

from . import scoring
from .models import Assessment, RawJob
from .normalize import (
    POST_SOURCES,
    classify_location,
    content_hash,
    fingerprint,
    has_phrase,
    html_to_text,
    lower_text,
    norm_company,
    norm_key,
)
from .profile import AI_OTHER, Bucket, Profile

# --- experience ----------------------------------------------------------------

_NUM = r"(\d{1,2}(?:\.\d)?)"
_YRS = r"(?:years?|yrs?)"
_EXPERIENCE_PATTERNS = (
    re.compile(rf"{_NUM}\s*(?:-|–|—|to)\s*\d{{1,2}}(?:\.\d)?\s*\+?\s*{_YRS}"),
    re.compile(rf"{_NUM}\s*\+\s*{_YRS}"),
    re.compile(rf"(?:minimum|min\.?|at ?least|over|more than)\s*(?:of\s*)?{_NUM}\s*\+?\s*{_YRS}"),
    re.compile(rf"{_NUM}\s*{_YRS}(?:\s*of)?(?:\s+[a-z/&-]+){{0,3}}?\s+(?:experience|exp\b|industry|work)"),
)
_NOT_EXPERIENCE_AFTER = re.compile(
    r"^\W{0,3}(?:\w+\W+){0,2}?(?:degree|program|programme|course|b\.?\s?tech|bachelor|master|"
    r"warranty|old\b|of age|integrated|dual|ago)"
)
_FRESHER = re.compile(
    r"\b(fresher|freshers|entry[- ]level|new grads?|new graduates?|recent graduates?|"
    r"graduate (?:trainee|engineer|program|programme|hire)|campus hire|"
    r"no (?:prior )?experience (?:required|needed)|0\s*(?:-|–|to)\s*[12]\s*(?:years?|yrs?)|"
    r"2027 (?:batch|graduates?|pass ?outs?|pass-outs?))\b"
)


def extract_min_years(text: str, hint: str | None = None) -> float | None:
    """The smallest experience requirement stated (smallest wins, so freshers are never cut)."""
    found: list[float] = []
    for source in (lower_text(hint), text):
        if not source:
            continue
        for pattern in _EXPERIENCE_PATTERNS:
            for m in pattern.finditer(source):
                if _NOT_EXPERIENCE_AFTER.search(source[m.end(): m.end() + 30]):
                    continue
                value = float(m.group(1))
                if value <= 20:
                    found.append(value)
        if _FRESHER.search(source):
            found.append(0.0)
    return min(found) if found else None


# --- batch, branch, cutoffs -------------------------------------------------------

_YEAR = re.compile(r"\b20(2[3-9])\b")
_BATCH_CONTEXT = re.compile(
    r"batch|pass(?:ed)?[ -]?outs?|passing out|graduat\w*|class of|year of passing|\byop\b|graduates"
)


def extract_batches(text: str) -> set[int]:
    years: set[int] = set()
    for m in _YEAR.finditer(text):
        window = text[max(0, m.start() - 40): m.end() + 40]
        if _BATCH_CONTEXT.search(window):
            years.add(2000 + int(m.group(1)))
    return years


_BRANCH_ONLY = (
    re.compile(r"circuit\s+branch", re.I),
    re.compile(
        r"\b(?:CSE|CS|IT|ECE|EEE|MCA)(?:\s*[/,&]\s*(?:CSE|CS|IT|ECE|EEE|MCA))*\s*"
        r"(?:branch(?:es)?|students|graduates|candidates)?\s*[Oo]nly\b"
    ),
    re.compile(r"\b[Oo]nly\s+(?:for\s+)?(?:CSE|CS|IT|ECE|EEE)\b"),
    re.compile(r"\bonly\s+(?:for\s+)?computer science", re.I),
    re.compile(r"computer science\s+(?:graduates|students|branch(?:es)?)?\s*only", re.I),
)
_ANY_BRANCH = re.compile(
    r"mechanical|all (?:engineering )?(?:branches|streams|disciplines)|any (?:engineering )?(?:branch|stream|discipline)",
    re.I,
)
_ELIGIBLE_BRANCHES = re.compile(
    r"(?:eligible|allowed|applicable)\s+(?:branch(?:es)?|disciplines?|streams?)\s*[:\-–]?\s*([^\n.]{3,140})", re.I
)
_CS_ABBR = re.compile(r"\b(?:CSE|CS|IT|ECE|EEE|MCA)\b")
_CS_WORDS = re.compile(r"computer science|information technology|electronics", re.I)


def branch_restricted(original: str) -> bool:
    """True when the posting limits applicants to CS/IT/circuit branches (case matters for CS/IT)."""
    hit = any(p.search(original) for p in _BRANCH_ONLY)
    if not hit:
        m = _ELIGIBLE_BRANCHES.search(original)
        if m and (_CS_ABBR.search(m.group(1)) or _CS_WORDS.search(m.group(1))) and not _ANY_BRANCH.search(m.group(1)):
            hit = True
    if hit and _ANY_BRANCH.search(original):
        return False
    return hit


_CGPA_PATTERNS = (
    re.compile(r"(?:minimum|min\.?|at ?least)\s*(?:of\s*)?(?:a\s*)?(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*10\s*)?(?:cgpa|cpi|gpa|sgpa)"),
    re.compile(
        r"(?:cgpa|cpi)\s*(?:of\s*|:\s*|>=\s*|≥\s*|>\s*|above\s*|greater than\s*|-\s*)?"
        r"(?:minimum\s*|min\.?\s*|at ?least\s*)?(\d{1,2}(?:\.\d{1,2})?)"
    ),
    re.compile(r"(\d{1,2}(?:\.\d{1,2})?)\s*\+?\s*(?:/\s*10\s*)?(?:cgpa|cpi)\b"),
)
_SCALE_AFTER = re.compile(r"^\s*-?\s*(?:point|pt\b|scale)")


def extract_cgpa_cutoff(text: str) -> float | None:
    values = []
    for pattern in _CGPA_PATTERNS:
        for m in pattern.finditer(text):
            if _SCALE_AFTER.search(text[m.end(): m.end() + 12]):
                continue
            value = float(m.group(1))
            if 5.0 <= value < 10.0:
                values.append(value)
    return max(values) if values else None


_PERCENT = re.compile(r"(\d{2}(?:\.\d{1,2})?)\s*%")
_PCT_IGNORE = re.compile(
    r"travel|remote|hike|increment|equity|bonus|discount|growth|customers|accuracy|share|commission|attendance|"
    r"uptime|reduction|improv|faster|revenue|efficien|automat|of (?:the )?(?:time|work|role)"
)
_PCT_ACADEMIC = re.compile(
    r"marks|percentage|aggregate|cutoff|cut-off|minimum|min\.?|at ?least|above|throughout|academics|"
    r"10th|12th|ssc|hsc|class|cgpa"
)
_PCT_SCHOOL = re.compile(r"10th|12th|\bx\b|\bxii\b|class|ssc|hsc|secondary|throughout|academics|school|matric")
_PCT_GRAD = re.compile(r"graduat|\bug\b|b\.?\s?tech|\bb\.?e\b|degree|aggregate|throughout|academics|engineering")


def extract_percent_cutoffs(text: str) -> tuple[float | None, float | None]:
    """(school cutoff, graduation cutoff) in percent, when the posting states them."""
    school: float | None = None
    grad: float | None = None
    for m in _PERCENT.finditer(text):
        value = float(m.group(1))
        if not 40 <= value < 100:
            continue
        window = text[max(0, m.start() - 60): m.end() + 60]
        if _PCT_IGNORE.search(window) or not _PCT_ACADEMIC.search(window):
            continue
        if _PCT_SCHOOL.search(window):
            school = max(school or 0.0, value)
        if _PCT_GRAD.search(window):
            grad = max(grad or 0.0, value)
    return school, grad


# --- other flags ---------------------------------------------------------------------

_IMMEDIATE = re.compile(
    r"immediate(?:ly)?\s+join|immediate joiners?|join(?:ing)?\s+(?:immediately|within\s+(?:\d{1,2}|a)\s*(?:days?|weeks?))|"
    r"notice period[^.\n]{0,25}(?:immediate|0\s*(?:-|to)\s*15|15 days|less than 15)"
)
_BOND = re.compile(r"service (?:agreement|bond)|bond period|\bbond\b[^.\n]{0,40}(?:years?|months?|rs\.?|inr|₹|lakh|amount)")
_PHD_REQUIRED = re.compile(
    r"ph\.?\s?d\.?[^.\n]{0,60}(?:required|mandatory|must)|(?:must|required to|need to)\s+(?:have|hold|possess)\s+(?:a\s+)?ph\.?\s?d"
)
_SCAM_EXTRA = re.compile(
    r"(?:registration|training|processing|joining|security)\s+(?:fee|fees|charges|deposit)|"
    r"pay(?:ment)?\s+(?:of\s+)?(?:rs\.?|inr|₹)\s*\d"
)
_SCREENING = {
    "online_assessment": re.compile(r"online (?:assessment|test)|\boa\b|coding assessment|hackerrank|hackerearth|codility|mettl|amcat|cocubes"),
    "aptitude_test": re.compile(r"aptitude"),
    "coding_test": re.compile(r"coding (?:test|round|challenge|assessment)|programming (?:test|round)|\bdsa round"),
    "take_home_assignment": re.compile(r"take[- ]home|\bassignment round|home assignment"),
    "hackathon": re.compile(r"hackathon"),
    "interview_rounds": re.compile(r"(?:technical|hr|managerial|final) (?:interview|round)|interview rounds?"),
}
_LEVEL = re.compile(
    r"\b(?:engineer|developer|scientist|analyst|sde|swe|associate|consultant|specialist|researcher)\s*(?:ii|iii|iv|2|3|4|5)\b"
)
_ROLE_WORD = re.compile(r"\b(engineer|developer|scientist|analyst|programmer|researcher|associate|trainee|graduate|architect)\b")
_INTERNSHIP = re.compile(r"\b(intern|internship|interns)\b")
_SENIOR_LINKEDIN_LEVELS = {"director", "executive"}


def _senior_title_reason(title_key: str, profile: Profile) -> str | None:
    if any(has_phrase(title_key, a) for a in profile.allow_titles):
        return None
    for phrase in profile.senior_titles:
        if has_phrase(title_key, phrase):
            return f"Senior role ({phrase})"
    if _LEVEL.search(title_key):
        return "Senior level (II or above)"
    return None


def _match_bucket(text_key: str, profile: Profile) -> Bucket | None:
    best: Bucket | None = None
    best_len, best_weight = 0, -1.0
    for bucket in profile.buckets:
        for phrase in bucket.phrases:
            if len(phrase) < best_len:
                break  # phrases are sorted longest first
            if has_phrase(text_key, phrase):
                if len(phrase) > best_len or bucket.weight > best_weight:
                    best, best_len, best_weight = bucket, len(phrase), bucket.weight
                break
    return best


def _skill_hits(text: str, skills) -> list[str]:
    return [name for name, pattern in skills if pattern.search(text)]


def assess(raw: RawJob, profile: Profile, now: datetime) -> Assessment:
    is_post = raw.source in POST_SOURCES
    description = html_to_text(raw.description)
    text = lower_text(f"{raw.title}\n{description}")
    original = f"{raw.title}\n{description}"
    title_key = norm_key(raw.title)

    location_class, work_mode = classify_location(raw.location, raw.is_remote, raw.work_mode_hint, raw.india_context)
    if location_class in ("unknown",) and is_post:
        # posts rarely carry a location field; look in the text instead
        location_class, work_mode = classify_location(description[:400], raw.is_remote, None, True)

    a = Assessment(
        raw=raw,
        fingerprint=fingerprint(raw.source, raw.url, raw.company, raw.title, raw.location, location_class),
        location_class=location_class,
        work_mode=work_mode,
        description_text=description,
        content_hash=content_hash(description),
    )
    penalty = 1.0
    job_level = str(raw.extra.get("job_level") or "").lower()

    # 1. Fresher only: senior roles are dropped entirely.
    if not is_post:
        reason = _senior_title_reason(title_key, profile)
        if reason:
            a.drop_reason = reason
            return a
    if job_level in _SENIOR_LINKEDIN_LEVELS:
        a.drop_reason = f"Senior role (LinkedIn level: {job_level})"
        return a
    for phrase in profile.senior_desc:
        if phrase in text:
            a.drop_reason = f"Experienced hiring ({phrase})"
            return a
    a.min_years = extract_min_years(text, raw.experience_hint)
    if a.min_years is not None and a.min_years >= profile.drop_min_years:
        a.drop_reason = f"Needs {a.min_years:g}+ years"
        return a
    if profile.drop_phd:
        m = _PHD_REQUIRED.search(text)
        if m and "prefer" not in m.group(0):
            a.drop_reason = "PhD required"
            return a

    # 2. Which role group.
    match_text = title_key if not is_post else norm_key(f"{raw.title} {description[:600]}")
    bucket = _match_bucket(match_text, profile)
    core = _skill_hits(text, profile.core_skills)
    familiar = _skill_hits(text, profile.familiar_skills)
    if bucket is None and any(has_phrase(match_text, w) for w in profile.ai_title_words):
        bucket = AI_OTHER
    if bucket is None and not is_post and len(core) >= profile.desc_min_hits and _ROLE_WORD.search(title_key):
        bucket = AI_OTHER
    a.role_group = bucket.id if bucket else None

    if bucket is None:
        blocked_by = next((p for p in profile.filtered_titles if has_phrase(title_key, p)), None)
        a.filter_reasons.append(f"Not a target role ({blocked_by})" if blocked_by else "Not a target role")

    if norm_company(raw.company) in profile.blocked_companies or norm_key(raw.company) in profile.blocked_companies:
        a.filter_reasons.append("Company on your blocked list")

    if "internship" not in profile.job_types and _INTERNSHIP.search(title_key):
        a.filter_reasons.append("Internship (not tracked)")

    if profile.location_weights.get(location_class) == "filtered":
        a.filter_reasons.append("Outside India (on-site)")

    # 3. Eligibility.
    batches = extract_batches(text)
    if batches & profile.batch_keep:
        a.flags.append("batch_2027")
    elif batches and batches <= profile.batch_filter_only:
        a.filter_reasons.append(f"Only for {', '.join(str(y) for y in sorted(batches))} batch")

    if branch_restricted(original):
        a.flags.append("branch_cs_only")
        penalty *= profile.branch_penalty

    cgpa = extract_cgpa_cutoff(text)
    if cgpa is not None:
        a.details["cgpa_cutoff"] = cgpa
        if cgpa > profile.match_cgpa:
            a.filter_reasons.append(f"CGPA cutoff {cgpa:g}")
    school_pct, grad_pct = extract_percent_cutoffs(text)
    if school_pct is not None:
        a.details["school_percent_cutoff"] = school_pct
        if school_pct > profile.match_pct_school:
            a.filter_reasons.append(f"Needs {school_pct:g}% in 10th/12th")
    if grad_pct is not None:
        a.details["graduation_percent_cutoff"] = grad_pct
        if grad_pct >= profile.graduation_pct_flag:
            a.flags.append("check_graduation_percent")

    if a.min_years is not None:
        for years, factor in profile.downrank_years:
            if a.min_years >= years:
                penalty *= factor
                a.flags.append("asks_1_year")
                break

    if _IMMEDIATE.search(text):
        a.flags.append("immediate_joiner")
        penalty *= profile.immediate_penalty
    if _BOND.search(text):
        a.flags.append("service_bond")
    if job_level == "mid-senior level":
        a.flags.append("linkedin_mid_senior")
        penalty *= 0.85

    if any(p in text for p in profile.scam_phrases) or _SCAM_EXTRA.search(text):
        a.flags.append("possible_scam")
        a.filter_reasons.append("Possible scam (asks for money)")

    a.screening_steps = [name for name, pattern in _SCREENING.items() if pattern.search(text)]

    # 4. Score.
    fresher = bool(_FRESHER.search(text)) or job_level in ("entry level", "internship")
    if fresher:
        a.flags.append("fresher_friendly")
    title_boost = any(has_phrase(title_key, b) for b in profile.boost_titles)
    a.rule_fit = scoring.rule_fit(
        in_bucket=bucket is not None and bucket is not AI_OTHER,
        ai_other=bucket is AI_OTHER,
        core_hits=len(core),
        familiar_hits=len(familiar),
        fresher=fresher,
        title_boost=title_boost,
        is_post=is_post,
    )
    location_weight = profile.location_weights.get(location_class, 0.8)
    a.weights = {
        "role": bucket.weight if bucket else 0.5,
        "location": location_weight if isinstance(location_weight, float) else 0.5,
        "freshness": scoring.freshness(profile, raw.posted_at, now),
        "penalty": round(penalty, 4),
    }
    a.score = scoring.combine(a.rule_fit, a.weights)
    a.details["skills_matched"] = core + familiar
    if is_post:
        a.flags.append("recruiter_post" if raw.source == "linkedin_post" else "found_via_search")

    # 5. Where it shows up.
    if a.filter_reasons:
        a.view = "filtered"
    elif bucket is None or not bucket.notify:
        a.view = "other"
    else:
        a.view = "main"
    a.notify_ok = (
        a.view == "main"
        and bucket is not None
        and bucket.notify
        and location_class not in ("other_india", "outside_india", "unknown")
    )
    return a


def assess_all(raws: list[RawJob], profile: Profile, now: datetime) -> tuple[list[Assessment], int]:
    """Assess a batch: (kept assessments, number of senior roles dropped)."""
    kept: list[Assessment] = []
    dropped = 0
    seen: set[str] = set()
    for raw in raws:
        if not raw.title or not raw.url:
            continue
        a = assess(raw, profile, now)
        if a.dropped:
            dropped += 1
            continue
        if a.fingerprint in seen:  # same job twice in one batch
            continue
        seen.add(a.fingerprint)
        kept.append(a)
    return kept, dropped


def quick_title_check(title: str, profile: Profile) -> bool:
    """Cheap pre-filter before fetching a full description: not senior, and plausibly ours."""
    key = norm_key(title)
    if _senior_title_reason(key, profile):
        return False
    if _match_bucket(key, profile) or any(has_phrase(key, w) for w in profile.ai_title_words):
        return True
    return bool(_ROLE_WORD.search(key)) and not any(has_phrase(key, p) for p in profile.filtered_titles)
