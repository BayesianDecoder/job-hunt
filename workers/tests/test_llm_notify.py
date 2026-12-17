from datetime import timedelta
from types import SimpleNamespace

import pytest

from conftest import NOW
from jobhunt import llm, notify
from jobhunt.db import MemoryStore


def base_job(**over):
    job = {"id": 1, "title": "ML Engineer", "company": "Acme", "location": "Bengaluru", "best_source": "greenhouse",
           "view": "main", "flags": [], "filter_reasons": [], "screening_steps": ["online_assessment"],
           "description": "Python, PyTorch, LLMs " * 20, "content_hash": "h1", "scored_by": "rules",
           "extra": {"weights": {"role": 1.0, "location": 1.0, "freshness": 1.0, "penalty": 1.0}}}
    job.update(over)
    return job


def triage(**over):
    data = {"fit": 90, "reason": "Strong LLM overlap.\nNo Kubernetes.", "is_entry_level": True}
    data.update(over)
    return llm.Triage(**data)


def test_apply_triage_scores_and_filters(profile):
    out = llm.apply_triage(base_job(), triage(), profile)
    assert out["score"] == 90 and out["scored_by"] == "llm" and out["view"] == "main"
    assert out["screening_steps"] == ["online_assessment"]
    assert llm.apply_triage(base_job(), triage(min_years_required=3), profile)["view"] == "filtered"
    one = llm.apply_triage(base_job(), triage(min_years_required=1), profile)
    assert "asks_1_year" in one["flags"] and one["score"] == 72
    assert "CGPA cutoff 8" in llm.apply_triage(base_job(), triage(cgpa_cutoff=8), profile)["filter_reasons"]
    assert llm.apply_triage(base_job(), triage(cgpa_cutoff=7.5), profile)["view"] == "main"
    branch = llm.apply_triage(base_job(), triage(branch_restricted_to_cs=True), profile)
    assert branch["score"] == 27


def test_apply_triage_names_posts(profile):
    post = base_job(title="Priya S. on LinkedIn: We're hiring", company="(from a LinkedIn post)", best_source="linkedin_post")
    out = llm.apply_triage(post, triage(company="Zeta", role_title="ML Engineer", how_to_apply="Email jobs@zeta.ai"), profile)
    assert out["company"] == "Zeta" and out["title"] == "ML Engineer" and out["extra"]["how_to_apply"] == "Email jobs@zeta.ai"


def test_llm_pass_budget_cache_and_quota(profile, monkeypatch):
    store = MemoryStore()
    store.ingest([{"fingerprint": f"f{i}", "url": f"https://x/{i}", "view": "main", "score": 80 - i,
                   "description": "LLM " * 100, "content_hash": "same" if i < 2 else f"h{i}", "title": "AI Engineer",
                   "company": "Acme", "flags": [], "filter_reasons": [], "extra": {}} for i in range(4)])
    calls = []

    def fake_call(client, model, prompt):
        calls.append(prompt)
        if len(calls) == 3:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return triage(fit=88), {"input_tokens": 500, "output_tokens": 60}

    monkeypatch.setattr(llm, "call_gemini", fake_call)
    monkeypatch.setattr("google.genai.Client", lambda api_key: object())
    settings = SimpleNamespace(gemini_api_key="k", gemini_model="m", llm_daily_budget=10, llm_per_run=10)
    result = llm.llm_pass(store, settings, profile, NOW, pause_seconds=0)
    # job 2 reuses job 1's cached answer (same description); the 4th call hits the quota and stops the pass
    assert result == {"scored": 3, "cached": 1, "failed": 1} and len(calls) == 3
    assert "Grades" not in calls[0] and "7.3" not in calls[0]  # no grades in prompts
    settings.llm_daily_budget = len(store.llm_log)
    assert llm.llm_pass(store, settings, profile, NOW) == {"skipped": "daily LLM budget used"}


def test_notifications_once_per_job_and_dead_devices_removed(profile, monkeypatch):
    store = MemoryStore()
    store.ingest([
        {"fingerprint": "a", "url": "u1", "view": "main", "notify_ok": True, "score": 86, "title": "AI Engineer",
         "company": "Acme", "location_class": "bengaluru", "posted_at": (NOW - timedelta(hours=2)).isoformat()},
        {"fingerprint": "b", "url": "u2", "view": "main", "notify_ok": True, "score": 90, "title": "Old",
         "company": "Beta", "location_class": "bengaluru", "posted_at": (NOW - timedelta(days=3)).isoformat()},
        {"fingerprint": "c", "url": "u3", "view": "main", "notify_ok": True, "score": 60, "title": "Weak",
         "company": "Gamma", "location_class": "bengaluru"},
    ])
    store.subs = [{"endpoint": "e1", "p256dh": "p", "auth": "a", "user_email": "v@x"},
                  {"endpoint": "e2", "p256dh": "p", "auth": "a", "user_email": "g@x"}]
    sent = []
    monkeypatch.setattr(notify, "_push", lambda sub, payload, s: sent.append((sub["endpoint"], payload["title"])) or
                        ("gone" if sub["endpoint"] == "e2" else "ok"))
    settings = SimpleNamespace(vapid_private_key="k", vapid_subject="mailto:x@example.com")
    assert notify.notify_top_matches(store, settings, profile, NOW) == 1
    assert sent == [("e1", "AI Engineer · Acme"), ("e2", "AI Engineer · Acme")]
    assert [s["endpoint"] for s in store.subs] == ["e1"]
    assert notify.notify_top_matches(store, settings, profile, NOW) == 0  # never twice


def test_summary_without_keys_still_records(profile):
    store = MemoryStore()
    settings = SimpleNamespace(vapid_private_key=None, vapid_subject="mailto:x@example.com")
    assert notify.send_summary(store, settings, NOW) == {"jobs": 0, "recipients": 0}
    assert store.notifications[-1]["kind"] == "summary"
