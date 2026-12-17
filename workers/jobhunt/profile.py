"""profile.yaml compiled into fast matchers."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .normalize import norm_key

# How each skill named in the profile shows up in job descriptions (lowercased text).
SKILL_PATTERNS: dict[str, str] = {
    "python": r"\bpython\b",
    "sql": r"\bsql\b",
    "pytorch": r"\bpytorch\b|\btorch\b",
    "scikit-learn": r"scikit|sklearn",
    "xgboost": r"xgboost|lightgbm|gradient boost",
    "llms": r"\bllms?\b|large language models?",
    "rag": r"\brag\b|retrieval[- ]augmented",
    "agentic ai": r"\bagentic\b|\bai agents?\b|autonomous agents?",
    "multi-agent systems": r"multi[- ]agent",
    "langgraph": r"langgraph",
    "langchain": r"langchain",
    "mcp": r"\bmcp\b|model context protocol",
    "aws bedrock": r"bedrock",
    "knowledge graphs": r"knowledge graphs?",
    "neo4j": r"neo4j",
    "faiss": r"\bfaiss\b|vector (?:db|database|store|search)",
    "embeddings": r"embeddings?",
    "hybrid retrieval and reranking": r"re-?rank|hybrid (?:search|retrieval)|\bbm25\b",
    "fine-tuning (lora, qlora, peft)": r"fine[- ]?tun|\blora\b|qlora|\bpeft\b",
    "hugging face": r"hugging ?face|transformers library",
    "nlp": r"\bnlp\b|natural language processing",
    "mlflow": r"mlflow",
    "dvc": r"\bdvc\b",
    "docker": r"docker|kubernetes|\bk8s\b",
    "github actions ci/cd": r"github actions|ci/?cd",
    "aws (ec2, s3, ecr, athena)": r"\baws\b|amazon web services|\bec2\b|\bs3\b|sagemaker",
    "time-series forecasting": r"time[- ]series|forecast",
    "llm evaluation": r"\bevals?\b|llm evaluation|evaluation (?:framework|pipeline|metrics?)",
    "tensorflow": r"tensorflow|\bkeras\b",
    "fastapi": r"fastapi",
    "flask": r"\bflask\b",
    "computer vision": r"computer vision|\bopencv\b|object detection|image (?:classification|segmentation)",
    "clip": r"\bclip\b",
    "ocr": r"\bocr\b",
    "speech (whisper)": r"whisper|speech recognition|\basr\b|text[- ]to[- ]speech",
    "reinforcement learning": r"reinforcement learning|\brlhf\b",
    "spectral feature extraction": r"spectral|signal processing",
    "large-scale data pipelines": r"data pipelines?|\betl\b|\bspark\b|big data|airflow",
    "c++": r"c\+\+",
    "javascript": r"javascript|typescript",
    "node.js": r"node\.?js",
    "express": r"express\.?js",
    "react": r"\breact\b",
    "mongodb": r"mongo",
    "pandas": r"pandas",
    "tableau": r"tableau|power ?bi",
}

LOCATION_KEYS = {
    "bengaluru": ("bengaluru", 1.0),
    "chennai": ("chennai", 0.95),
    "remote_india": ("remote_india", 1.0),
    "remote_global": ("remote_global_open_to_india", 0.9),
    "pan_india_incl": ("pan_india_incl_bengaluru_or_chennai", 0.95),
    "india_unspecified": ("india_unspecified", 0.9),
    "other_india": ("other_indian_city", 0.6),
    "outside_india": ("outside_india_onsite", "filtered"),
    "unknown": ("unknown", 0.8),
}

FRESHNESS_KEYS = (("under_24h", 24.0), ("1_to_3_days", 72.0), ("3_to_7_days", 168.0), ("over_7_days", math.inf))


@dataclass(frozen=True)
class Bucket:
    id: str
    weight: float
    notify: bool
    phrases: tuple[str, ...]


AI_OTHER = Bucket(id="ai_other", weight=0.9, notify=True, phrases=())


def _skill_regex(name: str) -> re.Pattern:
    pattern = SKILL_PATTERNS.get(name.lower())
    if pattern is None:
        pattern = rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])"
    return re.compile(pattern)


def _number_in(text: object, default: float) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
    return float(m.group(1)) if m else default


@dataclass
class Profile:
    raw: dict
    buckets: tuple[Bucket, ...]
    ai_title_words: tuple[str, ...]
    desc_min_hits: int
    allow_titles: tuple[str, ...]
    senior_titles: tuple[str, ...]
    senior_desc: tuple[str, ...]
    drop_min_years: float
    downrank_years: tuple[tuple[float, float], ...]
    drop_phd: bool
    boost_titles: tuple[str, ...]
    filtered_titles: tuple[str, ...]
    scam_phrases: tuple[str, ...]
    blocked_companies: frozenset[str]
    job_types: frozenset[str]
    match_cgpa: float
    match_pct_school: float
    graduation_pct_flag: float
    batch_keep: frozenset[int]
    batch_filter_only: frozenset[int]
    branch_penalty: float
    immediate_penalty: float
    location_weights: dict[str, float | str]
    core_skills: tuple[tuple[str, re.Pattern], ...]
    familiar_skills: tuple[tuple[str, re.Pattern], ...]
    freshness: tuple[tuple[float, float], ...]
    notify_min: float
    notify_max_age_h: float
    top_min: float
    summary: str
    rubric: str
    searches: dict
    watchlist: dict

    def bucket(self, bucket_id: str | None) -> Bucket | None:
        if bucket_id == AI_OTHER.id:
            return AI_OTHER
        return next((b for b in self.buckets if b.id == bucket_id), None)

    @property
    def group_names(self) -> list[str]:
        return [b.id for b in self.buckets]


def compile_profile(data: dict) -> Profile:
    seniority = data.get("seniority") or {}
    filtered = data.get("filtered") or {}
    elig = data.get("eligibility") or {}
    detection = data.get("ai_detection") or {}
    scoring = data.get("scoring") or {}
    candidate = data.get("candidate") or {}
    actual = candidate.get("actual_grades") or {}
    match_as = elig.get("match_as") or {}

    buckets = tuple(
        Bucket(
            id=b["id"],
            weight=float(b.get("weight", 1.0)),
            notify=bool(b.get("notify", True)),
            phrases=tuple(sorted({norm_key(t) for t in b.get("titles", []) if norm_key(t)}, key=len, reverse=True)),
        )
        for b in data.get("role_buckets", [])
        if b.get("enabled", True)
    )

    locations = data.get("locations") or {}
    location_weights: dict[str, float | str] = {}
    for cls, (key, default) in LOCATION_KEYS.items():
        value = locations.get(key, default)
        location_weights[cls] = value if isinstance(value, str) else float(value)

    fresh_cfg = scoring.get("freshness") or {}
    freshness = tuple((hours, float(fresh_cfg.get(key, 1.0 if hours <= 24 else 0.5))) for key, hours in FRESHNESS_KEYS)

    downrank = seniority.get("downrank_if_min_years") or {}
    skills = data.get("skills") or {}
    batch = elig.get("batch") or {}

    pct_school = min(
        float(match_as.get("class_10_percent", actual.get("class_10_percent", 0)) or 0),
        float(match_as.get("class_12_percent", actual.get("class_12_percent", 0)) or 0),
    )

    return Profile(
        raw=data,
        buckets=buckets,
        ai_title_words=tuple(norm_key(w) for w in detection.get("title_keywords_whole_word", []) if norm_key(w)),
        desc_min_hits=int(detection.get("description_min_core_skill_hits", 3)),
        allow_titles=tuple(norm_key(t) for t in seniority.get("allow_titles", [])),
        senior_titles=tuple(norm_key(t) for t in seniority.get("drop_if_title_has", []) if norm_key(t)),
        senior_desc=tuple(p.lower() for p in seniority.get("drop_if_description_has", [])),
        drop_min_years=float(seniority.get("drop_if_min_years_at_least", 2)),
        downrank_years=tuple(sorted((float(k), float(v)) for k, v in downrank.items())),
        drop_phd=bool(seniority.get("drop_phd_only", True)),
        boost_titles=tuple(norm_key(t) for t in seniority.get("boost_if_title_has", []) if norm_key(t)),
        filtered_titles=tuple(norm_key(t) for t in filtered.get("title_has", []) if norm_key(t)),
        scam_phrases=tuple(p.lower() for p in filtered.get("possible_scam_phrases", [])),
        blocked_companies=frozenset(norm_key(c) for c in filtered.get("companies", []) or []),
        job_types=frozenset(candidate.get("job_types", ["full_time"])),
        match_cgpa=float(match_as.get("cgpa", actual.get("cgpa", 10)) or 10),
        match_pct_school=pct_school or 100.0,
        graduation_pct_flag=_number_in(elig.get("graduation_percent"), 70.0),
        batch_keep=frozenset(int(y) for y in batch.get("keep", [])),
        batch_filter_only=frozenset(int(y) for y in batch.get("filter_if_only", [])),
        branch_penalty=float((elig.get("branch") or {}).get("penalty", 0.3)),
        immediate_penalty=float((elig.get("immediate_joiner") or {}).get("penalty", 0.5)),
        location_weights=location_weights,
        core_skills=tuple((s, _skill_regex(s)) for s in skills.get("core", [])),
        familiar_skills=tuple((s, _skill_regex(s)) for s in skills.get("familiar", [])),
        freshness=freshness,
        notify_min=float((scoring.get("notify") or {}).get("min_score", 75)),
        notify_max_age_h=float((scoring.get("notify") or {}).get("max_age_hours", 24)),
        top_min=float((scoring.get("top_matches") or {}).get("min_score", 50)),
        summary=str(data.get("summary_for_matching", "")).strip(),
        rubric=str(scoring.get("llm_rubric", "")).strip(),
        searches=data.get("searches") or {},
        watchlist=data.get("watchlist_seed") or {},
    )
