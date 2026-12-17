"""Settings from environment variables, and the matching profile."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    supabase_url: str | None
    supabase_key: str | None
    gemini_api_key: str | None
    gemini_model: str
    llm_daily_budget: int
    llm_per_run: int
    tavily_api_key: str | None
    google_alerts_feeds: tuple[str, ...]
    vapid_private_key: str | None
    vapid_subject: str
    dashboard_url: str
    max_board_units_per_site: int

    @property
    def has_db(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)


def load_settings() -> Settings:
    feeds = tuple(
        line.strip()
        for line in (_env("GOOGLE_ALERTS_FEEDS", "") or "").replace(",", "\n").splitlines()
        if line.strip().startswith("http")
    )
    return Settings(
        supabase_url=(_env("SUPABASE_URL") or "").rstrip("/") or None,
        supabase_key=_env("SUPABASE_SECRET_KEY") or _env("SUPABASE_SERVICE_ROLE_KEY"),  # sb_secret_... (or the legacy service_role key)
        gemini_api_key=_env("GEMINI_API_KEY"),
        gemini_model=_env("GEMINI_MODEL", "gemini-3.1-flash-lite") or "gemini-3.1-flash-lite",
        llm_daily_budget=int(_env("LLM_DAILY_BUDGET", "400") or 400),
        llm_per_run=int(_env("LLM_PER_RUN", "40") or 40),
        tavily_api_key=_env("TAVILY_API_KEY"),
        google_alerts_feeds=feeds,
        vapid_private_key=_env("VAPID_PRIVATE_KEY"),
        vapid_subject=_env("VAPID_SUBJECT", "mailto:you@example.com") or "mailto:you@example.com",
        dashboard_url=(_env("DASHBOARD_URL", "") or "").rstrip("/"),
        max_board_units_per_site=int(_env("MAX_BOARD_UNITS_PER_SITE", "12") or 12),
    )


def load_profile_dict() -> dict:
    """The profile comes from the PROFILE_YAML secret, or a local file for development."""
    text = _env("PROFILE_YAML")
    if text:
        return yaml.safe_load(text)
    candidates = [Path(p) for p in [_env("PROFILE_PATH")] if p] + [
        Path.cwd() / "profile.local.yaml",
        REPO_ROOT / "profile.local.yaml",
        REPO_ROOT / "profile.example.yaml",
    ]
    for path in candidates:
        if path.is_file():
            return yaml.safe_load(path.read_text(encoding="utf-8"))
    raise FileNotFoundError("No profile: set PROFILE_YAML (the file's contents) or PROFILE_PATH")
