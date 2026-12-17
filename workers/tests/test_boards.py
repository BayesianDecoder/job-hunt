from jobspy.model import Country, JobPost, Location, Site

from jobhunt.adapters import boards


class FakeLinkedIn:
    inputs = []

    def __init__(self):
        self.error = None
        self.details_asked = []

    def scrape(self, scraper_input):
        FakeLinkedIn.inputs.append(scraper_input)
        FakeLinkedIn.last = self
        return [
            JobPost(id="li-1", title="Machine Learning Engineer", company="Acme", job_url="https://www.linkedin.com/jobs/view/1",
                    location=Location(city="Bengaluru", state="Karnataka", country=Country.INDIA)),
            JobPost(id="li-2", title="Senior Manager", company="Beta", job_url="https://www.linkedin.com/jobs/view/2"),
        ]

    def _fetch_details(self, job_id):
        self.details_asked.append(job_id)
        return {"description": f"Full description for {job_id}", "job_level": "entry level", "not_a_field": 1}


class Blocked:
    def __init__(self):
        self.error = "unexpected page with no jobs (blocked?)"

    def scrape(self, scraper_input):
        return []


def test_two_pass_details_and_cap(monkeypatch):
    monkeypatch.setitem(boards.SCRAPER_MAPPING, Site.LINKEDIN, FakeLinkedIn)
    monkeypatch.setattr(boards.time, "sleep", lambda s: None)
    result = boards.search("linkedin", '"machine learning" OR "AI engineer"', "bengaluru", 3, 2,
                           title_ok=lambda t: "Senior" not in t)
    scraper = FakeLinkedIn.last
    assert scraper.details_asked == ["1"]  # only the job whose title passed
    first, second = result.jobs
    assert first.description == "Full description for 1" and first.extra == {"job_level": "entry level"}
    assert first.location == "Bengaluru, Karnataka, India" and first.india_context
    assert second.description is None
    assert result.capped  # 2 results for 2 wanted: split the search next time
    sent = FakeLinkedIn.inputs[-1]
    assert sent.location == "Bengaluru, Karnataka, India" and sent.hours_old == 3 and not sent.fetch_description


def test_blocked_search_is_an_error(monkeypatch):
    monkeypatch.setitem(boards.SCRAPER_MAPPING, Site.NAUKRI, Blocked)
    result = boards.search("naukri", "ml", "india", 2, 50, title_ok=lambda t: True)
    assert result.error and not result.jobs


def test_google_phrase_and_or_split():
    assert boards.split_or_terms('"a b" OR c OR "d"') == ['"a b"', "c", '"d"']
    assert boards.google_phrase('"ml" OR "ai" OR x OR y OR z', "Chennai", 2) == '"ml" OR "ai" OR x OR y jobs in Chennai since yesterday'
    assert boards.google_phrase("x", "India", 120).endswith("in the last week")
