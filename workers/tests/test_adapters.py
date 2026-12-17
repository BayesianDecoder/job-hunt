import httpx
import pytest

from conftest import NOW, fixture_bytes
from jobhunt.adapters import careers, discovery
from jobhunt.adapters.base import SourceBlocked, request_json


def client_for(routes: dict[str, tuple[int, bytes]]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for prefix, (status, body) in routes.items():
            if url.startswith(prefix):
                return httpx.Response(status, content=body)
        return httpx.Response(404, json={"error": "not found"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_greenhouse():
    client = client_for({"https://boards-api.greenhouse.io/v1/boards/acme/jobs": (200, fixture_bytes("greenhouse.json"))})
    result = careers.greenhouse(client, "acme", "Acme")
    assert result.complete and len(result.jobs) == 2
    first = result.jobs[0]
    assert first.feed_key == "greenhouse:acme" and first.source_job_id == "101"
    assert first.location == "Bengaluru, India" and first.posted_at.hour == 14


def test_lever():
    client = client_for({"https://api.lever.co/v0/postings/beta": (200, fixture_bytes("lever.json"))})
    result = careers.lever(client, "beta", "Beta")
    job = result.jobs[0]
    assert job.apply_url.endswith("/apply") and job.work_mode_hint == "hybrid"
    assert "Graduating in 2026 or 2027" in job.description and job.location == "Chennai"


def test_ashby_skips_unlisted():
    client = client_for({"https://api.ashbyhq.com/posting-api/job-board/gamma": (200, fixture_bytes("ashby.json"))})
    result = careers.ashby(client, "gamma", "Gamma")
    assert [j.title for j in result.jobs] == ["Forward Deployed Engineer"]
    assert result.jobs[0].is_remote and "Bengaluru" in result.jobs[0].location


def test_workday_keeps_recent_and_reads_details():
    client = client_for({
        "https://delta.wd5.myworkdayjobs.com/wday/cxs/delta/External/jobs": (200, fixture_bytes("workday_list.json")),
        "https://delta.wd5.myworkdayjobs.com/wday/cxs/delta/External/job/": (200, fixture_bytes("workday_detail.json")),
    })
    result = careers.workday(client, "delta.wd5.myworkdayjobs.com", "delta", "External", "Delta", ["data"], 48, NOW)
    assert len(result.jobs) == 1 and not result.complete
    job = result.jobs[0]
    assert job.title == "Data Scientist - Graduate" and "2027 graduates" in job.description
    assert job.url.startswith("https://delta.wd5.myworkdayjobs.com/External/job/")


def test_google_alerts_feed():
    client = client_for({"https://www.google.com/alerts/feeds/": (200, fixture_bytes("google_alerts.xml"))})
    result = discovery.google_alerts(client, "https://www.google.com/alerts/feeds/000/111")
    post, wellfound, linkedin = result.jobs
    assert post.source == "linkedin_post" and post.url == "https://www.linkedin.com/posts/priya-s_hiring-ml-activity-1"
    assert "2027 batch" in post.description and "<b>" not in post.title
    assert (wellfound.source, wellfound.title, wellfound.company, wellfound.location) == (
        "wellfound", "Machine Learning Engineer", "Epsilon AI", "Bengaluru")
    assert (linkedin.source, linkedin.title, linkedin.company) == ("linkedin", "AI Engineer", "Zeta")
    assert linkedin.location == "Chennai, Tamil Nadu, India"


def test_tavily_keeps_job_pages_only():
    client = client_for({"https://api.tavily.com/search": (200, fixture_bytes("tavily.json"))})
    result = discovery.tavily(client, "key", "q", ["wellfound.com"], "day")
    assert [(j.title, j.company) for j in result.jobs] == [("AI Engineer", "Theta Labs")]


def test_blocked_sites_raise_at_once():
    client = client_for({"https://blocked.example": (429, b"slow down")})
    with pytest.raises(SourceBlocked):
        request_json(client, "https://blocked.example/x")
