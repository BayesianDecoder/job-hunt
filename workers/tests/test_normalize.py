from datetime import date, timedelta

import pytest

from conftest import NOW
from jobhunt.normalize import (
    classify_location,
    content_hash,
    fingerprint,
    html_to_text,
    norm_company,
    norm_key,
    parse_posted_text,
    to_utc,
)


@pytest.mark.parametrize("location,is_remote,hint,india_ctx,expected", [
    ("Bengaluru, Karnataka, India", None, None, False, ("bengaluru", "onsite")),
    ("Bangalore", None, None, False, ("bengaluru", "onsite")),
    ("Chennai, Tamil Nadu", None, None, False, ("chennai", "onsite")),
    ("Hybrid - Pune, Bengaluru", None, None, True, ("pan_india_incl", "hybrid")),
    ("Hyderabad, Telangana, India", None, None, False, ("other_india", "onsite")),
    ("India", None, None, True, ("india_unspecified", "onsite")),
    ("Remote", None, None, True, ("remote_india", "remote")),
    ("Remote", None, None, False, ("remote_global", "remote")),
    ("Remote - India", None, None, False, ("remote_india", "remote")),
    ("Remote, US", None, None, True, ("remote_global", "remote")),
    ("San Francisco, CA", None, None, False, ("outside_india", "onsite")),
    ("Bengaluru", True, None, False, ("remote_india", "remote")),
    ("Chennai", None, "hybrid", False, ("chennai", "hybrid")),
    (None, None, None, False, ("unknown", "unknown")),
])
def test_classify_location(location, is_remote, hint, india_ctx, expected):
    assert classify_location(location, is_remote, hint, india_ctx) == expected


def test_norm_helpers():
    assert norm_key("SDE-2 (Bengaluru)") == "sde 2 bengaluru"
    assert norm_key("C++ / AI/ML") == "c++ ai ml"
    assert norm_company("Razorpay Software Private Limited") == "razorpay"
    assert norm_company("The Math Company") == "math"
    assert norm_company("Tata Elxsi") == "tata elxsi"


def test_same_job_on_two_sites_has_one_fingerprint():
    a = fingerprint("linkedin", "https://linkedin.com/jobs/view/1", "Razorpay Software Private Limited",
                    "Machine Learning Engineer - 2027 Batch", "Bengaluru, Karnataka, India", "bengaluru")
    b = fingerprint("greenhouse", "https://boards.greenhouse.io/razorpay/jobs/9", "Razorpay",
                    "Machine Learning Engineer", "Bangalore", "bengaluru")
    assert a == b
    c = fingerprint("greenhouse", "https://x", "Razorpay", "Machine Learning Engineer", "Chennai", "chennai")
    assert c != a  # same title in another city is another opening


def test_posts_fingerprint_by_url():
    one = fingerprint("linkedin_post", "https://linkedin.com/posts/a", "x", "y", None, "unknown")
    two = fingerprint("linkedin_post", "https://linkedin.com/posts/b", "x", "y", None, "unknown")
    assert one.startswith("post:") and one != two


def test_html_to_text_handles_escaped_html():
    text = html_to_text("&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;")
    assert "Hello & welcome" in text and "Python" in text and "<" not in text


def test_content_hash_only_for_full_descriptions():
    assert content_hash("short snippet") is None
    assert content_hash("x " * 150) is not None


def test_dates():
    assert parse_posted_text("Posted Today", NOW) == NOW
    assert parse_posted_text("Posted Yesterday", NOW) == NOW - timedelta(days=1)
    assert parse_posted_text("Posted 30+ Days Ago", NOW) == NOW - timedelta(days=30)
    assert to_utc(1797400000000).year == 2026
    assert to_utc(date(2026, 12, 17)).tzinfo is not None
    assert to_utc("2026-12-16T09:00:00-05:00").hour == 14
