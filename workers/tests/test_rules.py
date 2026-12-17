from datetime import timedelta

import pytest

from conftest import NOW
from jobhunt.models import RawJob
from jobhunt.rules import (
    assess,
    assess_all,
    branch_restricted,
    extract_batches,
    extract_cgpa_cutoff,
    extract_min_years,
    extract_percent_cutoffs,
    quick_title_check,
)

AI_TEXT = ("Build LLM agents and RAG pipelines in Python and PyTorch on AWS. Embeddings, FAISS, LangGraph. "
           "0-1 years of experience; freshers welcome.")


def job(title, text=AI_TEXT, location="Bengaluru, Karnataka, India", source="linkedin", company="Acme",
        hours_ago=3, **kw):
    return RawJob(source=source, title=title, company=company, url=f"https://example.com/{title}/{location}",
                  location=location, description=text, posted_at=NOW - timedelta(hours=hours_ago), **kw)


@pytest.mark.parametrize("title,text,reason", [
    ("Senior Machine Learning Engineer", AI_TEXT, "Senior role"),
    ("Sr. Data Scientist", AI_TEXT, "Senior role"),
    ("Lead AI Engineer", AI_TEXT, "Senior role"),
    ("Software Engineer II", AI_TEXT, "Senior"),
    ("SDE-2 Backend", AI_TEXT, "Senior role"),
    ("Engineering Manager, ML", AI_TEXT, "Senior role"),
    ("Product Manager", AI_TEXT, "Senior role"),
    ("ML Engineer", "Requires 3-5 years of experience in production ML.", "Needs 3+ years"),
    ("AI Engineer", "Minimum 2 years of experience with LLMs.", "Needs 2+ years"),
    ("Research Scientist", "PhD required in machine learning.", "PhD required"),
    ("Data Scientist", "Lateral hiring for our analytics team.", "Experienced hiring"),
])
def test_senior_roles_are_dropped(profile, title, text, reason):
    a = assess(job(title, text), profile, NOW)
    assert a.dropped and reason in a.drop_reason


@pytest.mark.parametrize("title", ["Member of Technical Staff", "Associate Product Manager", "SDE 1", "AI Engineer Trainee"])
def test_entry_titles_that_look_senior_are_kept(profile, title):
    assert not assess(job(title), profile, NOW).dropped


def test_strong_fresh_ai_match_goes_to_main_and_notifies(profile):
    a = assess(job("Machine Learning Engineer"), profile, NOW)
    assert a.role_group == "ai_ml_engineering" and a.view == "main"
    assert a.score >= 75 and a.notify_ok
    assert "fresher_friendly" in a.flags


def test_one_year_ask_is_kept_but_ranked_lower(profile):
    a = assess(job("Data Scientist", AI_TEXT.replace("0-1 years of experience; freshers welcome.", "1+ year of experience.")), profile, NOW)
    assert not a.dropped and "asks_1_year" in a.flags and a.weights["penalty"] == pytest.approx(0.8)


def test_qa_roles_go_to_other_roles(profile):
    a = assess(job("SDET", "Automation testing with Python and Selenium."), profile, NOW)
    assert a.role_group == "qa_testing" and a.view == "other" and not a.notify_ok


def test_quant_and_unrelated_roles_are_filtered_not_deleted(profile):
    quant = assess(job("Quantitative Analyst", "Derivatives pricing."), profile, NOW)
    assert quant.view == "filtered" and not quant.dropped
    mech = assess(job("Graduate Engineer Trainee", "Mechanical design and CAD drawings."), profile, NOW)
    assert mech.view == "filtered" and "Not a target role" in mech.filter_reasons[0]


def test_generic_title_with_ai_description_counts_as_ai(profile):
    a = assess(job("Software Engineer", AI_TEXT), profile, NOW)
    assert a.role_group == "sde"  # a title match wins over description
    b = assess(job("Associate Consultant", AI_TEXT), profile, NOW)
    assert b.role_group == "ai_other" and b.view == "main"


def test_locations(profile):
    assert assess(job("AI Engineer", location="Chennai"), profile, NOW).notify_ok
    hyd = assess(job("AI Engineer", location="Hyderabad"), profile, NOW)
    assert hyd.view == "main" and not hyd.notify_ok and hyd.weights["location"] == pytest.approx(0.6)
    sf = assess(job("AI Engineer", location="San Francisco, CA", source="greenhouse"), profile, NOW)
    assert sf.view == "filtered" and "Outside India" in sf.filter_reasons[0]
    remote_global = assess(job("AI Engineer", location="Remote", source="greenhouse"), profile, NOW)
    assert remote_global.location_class == "remote_global" and remote_global.view == "main"


def test_cutoffs_use_match_as_values(profile):
    ok = assess(job("Data Scientist", AI_TEXT + " Minimum 7.5 CGPA."), profile, NOW)
    assert ok.view == "main" and ok.details["cgpa_cutoff"] == 7.5
    high = assess(job("Data Scientist", AI_TEXT + " Minimum 8 CGPA required."), profile, NOW)
    assert high.view == "filtered" and "CGPA cutoff 8" in high.filter_reasons
    school = assess(job("Data Scientist", AI_TEXT + " 92% in 10th and 12th required."), profile, NOW)
    assert "Needs 92% in 10th/12th" in school.filter_reasons


def test_batch_branch_and_other_flags(profile):
    old = assess(job("Software Engineer", AI_TEXT + " Open to 2025 and 2026 batch only."), profile, NOW)
    assert old.view == "filtered" and old.filter_reasons[0].startswith("Only for 2025, 2026 batch")
    ours = assess(job("Software Engineer", AI_TEXT + " 2026/2027 batch graduates."), profile, NOW)
    assert "batch_2027" in ours.flags
    cs = assess(job("Software Engineer", AI_TEXT + " CSE/IT only."), profile, NOW)
    assert "branch_cs_only" in cs.flags and cs.weights["penalty"] == pytest.approx(0.3)
    bond = assess(job("Software Engineer", AI_TEXT + " 2 year service agreement. Immediate joiners."), profile, NOW)
    assert {"service_bond", "immediate_joiner"} <= set(bond.flags)
    scam = assess(job("AI Trainer", "Pay a registration fee of Rs 999 to start."), profile, NOW)
    assert scam.view == "filtered" and "possible_scam" in scam.flags


def test_screening_steps_never_filter(profile):
    a = assess(job("AI Engineer", AI_TEXT + " Online assessment, then a coding round and technical interview."), profile, NOW)
    assert a.view == "main" and {"online_assessment", "coding_test", "interview_rounds"} <= set(a.screening_steps)


def test_recruiter_posts_are_matched_on_text(profile):
    post = RawJob(source="linkedin_post", title="Priya S. on LinkedIn: We're hiring", company="(from a LinkedIn post)",
                  url="https://www.linkedin.com/posts/x", description="Hiring ML engineers in Bengaluru, 2027 batch. Python, PyTorch, LLMs.",
                  posted_at=NOW, india_context=True)
    a = assess(post, profile, NOW)
    assert a.view == "main" and a.role_group is not None and "recruiter_post" in a.flags and a.location_class == "bengaluru"


def test_linkedin_levels(profile):
    assert assess(job("AI Engineer", extra={"job_level": "director"}), profile, NOW).dropped
    mid = assess(job("AI Engineer", extra={"job_level": "mid-senior level"}), profile, NOW)
    assert not mid.dropped and "linkedin_mid_senior" in mid.flags


def test_assess_all_dedups_and_counts_drops(profile):
    kept, dropped = assess_all([job("AI Engineer"), job("AI Engineer"), job("Senior AI Engineer")], profile, NOW)
    assert len(kept) == 1 and dropped == 1


def test_quick_title_check(profile):
    assert quick_title_check("Machine Learning Engineer", profile)
    assert not quick_title_check("Senior Software Engineer", profile)
    assert not quick_title_check("Sales Executive", profile)


@pytest.mark.parametrize("text,expected", [
    ("experience: 0 - 2 years; 5+ years preferred", 0.0),
    ("4-year degree and 1+ year of experience", 1.0),
    ("we are a 10+ years old company", None),
    ("3+ years in the industry", 3.0),
    ("freshers can apply", 0.0),
    ("founded 15 years ago", None),
])
def test_extract_min_years(text, expected):
    assert extract_min_years(text) == expected


def test_extract_min_years_uses_naukri_hint():
    assert extract_min_years("", "2-7 Yrs") == 2.0


def test_cutoff_extractors():
    assert extract_cgpa_cutoff("minimum cgpa of 7.0 on a 10 point scale") == 7.0
    assert extract_cgpa_cutoff("cgpa 10 point scale") is None
    assert extract_cgpa_cutoff("8+ cgpa required") == 8.0
    assert extract_percent_cutoffs("60% throughout in 10th, 12th and graduation") == (60.0, 60.0)
    assert extract_percent_cutoffs("50% travel required") == (None, None)
    assert extract_batches("open to 2026 and 2027 batch graduates") == {2026, 2027}
    assert extract_batches("copyright 2026") == set()


def test_branch_restriction():
    assert branch_restricted("CSE/IT only")
    assert branch_restricted("Eligible branches: CSE, IT, ECE")
    assert branch_restricted("Circuit branches")
    assert not branch_restricted("it only takes a minute")
    assert not branch_restricted("All branches eligible. CSE/IT preferred")
