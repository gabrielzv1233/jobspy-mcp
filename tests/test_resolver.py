from __future__ import annotations

import json

import pytest

from jobspy_mcp.cache import find_job, save_jobs
from jobspy_mcp.resolver import InvalidJobURL, canonical_job_url, fetch_job_page


def test_indeed_url_normalization():
    url, key = canonical_job_url("https://www.indeed.com/viewjob?vjk=F69E18C0632FDC3D")
    assert key == "indeed:f69e18c0632fdc3d"
    assert url == "https://www.indeed.com/viewjob?jk=f69e18c0632fdc3d"


@pytest.mark.parametrize("url", [
    "http://www.indeed.com/viewjob?jk=f69e18c0632fdc3d",
    "https://evil.example/viewjob?jk=f69e18c0632fdc3d",
    "https://www.indeed.com.evil.example/viewjob?jk=f69e18c0632fdc3d",
    "https://localhost/admin",
    "https://www.indeed.com/viewjob?jk=bad",
    "https://www.linkedin.com/in/example",
    "https://careers.fedex.com/not-a-job",
])
def test_rejects_unapproved_urls(url):
    with pytest.raises(InvalidJobURL):
        canonical_job_url(url)


def test_linkedin_and_fedex():
    assert canonical_job_url("https://www.linkedin.com/jobs/view/some-title-1234567890/") == (
        "https://www.linkedin.com/jobs/view/1234567890", "linkedin:1234567890"
    )
    assert canonical_job_url(
        "https://careers.fedex.com/ph-switcher-pt-1/job/P25-384560-2"
    )[1] is None


def test_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBSPY_CACHE_PATH", str(tmp_path / "jobs.sqlite3"))
    job = {
        "id": "in-f69e18c0632fdc3d",
        "site": "indeed",
        "job_url": "https://www.indeed.com/viewjob?jk=f69e18c0632fdc3d",
        "title": "Test",
        "description": "Weekends $20 per hour",
    }
    assert save_jobs([job]) == 1
    result = find_job("indeed:f69e18c0632fdc3d")
    assert result["source"] == "jobspy-cache"
    assert result["job"]["description"] == job["description"]
    assert find_job("indeed:0000000000000000") is None


def test_jsonld_parse_without_live_network(monkeypatch):
    import jobspy_mcp.resolver as resolver

    class Response:
        status_code = 200
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return None
        def iter_bytes(self):
            markup = '<script type="application/ld+json">' + json.dumps({
                "@type": "JobPosting", "title": "Tester",
                "employmentType": "PART_TIME",
                "description": "<p>Saturday, $21 per hour</p>"
            }) + "</script>"
            yield markup.encode()

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["follow_redirects"] is False
            assert kwargs["trust_env"] is False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return None
        def stream(self, method, url, headers):
            return Response()

    monkeypatch.setattr(resolver.httpx, "Client", Client)
    result = fetch_job_page("https://careers.fedex.com/example/job/id")
    assert result["job"]["title"] == "Tester"
    assert result["job"]["employmentType"] == "PART_TIME"
    assert "Saturday" in result["job"]["description"]


@pytest.mark.asyncio
async def test_get_job_by_url_uses_cache(tmp_path, monkeypatch):
    import jobspy_mcp.server as server
    monkeypatch.setenv("JOBSPY_CACHE_PATH", str(tmp_path / "jobs.sqlite3"))
    save_jobs([{
        "id": "in-f69e18c0632fdc3d",
        "title": "Cached job",
        "description": "Hours: Flexible",
        "schedule_evidence": ["legacy"],
    }])
    def should_not_fetch(url):
        raise AssertionError("Should use SQLite cache")
    monkeypatch.setattr(server, "fetch_job_page", should_not_fetch)
    found = await server.get_job_by_url(
        "https://www.indeed.com/viewjob?jk=f69e18c0632fdc3d"
    )
    assert found["job"]["title"] == "Cached job"
    assert found["source"] == "jobspy-cache"
    assert found["job"]["description"] == "Hours: Flexible"
    assert "schedule_evidence" not in found["job"]
    filtered = await server.get_job_by_url(found["url"], exclude_fields=["description"])
    assert "description" not in filtered["job"]
    assert found["job"]["description"] == "Hours: Flexible"


@pytest.mark.asyncio
async def test_search_populates_cache(tmp_path, monkeypatch):
    import pandas as pd
    import jobspy_mcp.server as server
    monkeypatch.setenv("JOBSPY_CACHE_PATH", str(tmp_path / "jobs.sqlite3"))
    monkeypatch.setattr(server, "_run_scrape", lambda kw: pd.DataFrame([{
        "id": "in-f69e18c0632fdc3d",
        "site": "indeed",
        "title": "Student job",
        "description": "Pay: $17 per hour\nSchedule: weekends",
    }]))
    full = await server.search_jobs(site_name=["indeed"])
    assert full["jobs"][0]["description"] == "Pay: $17 per hour\nSchedule: weekends"
    assert "schedule_evidence" not in full["jobs"][0]
    assert "pay_evidence" not in full["jobs"][0]
    result = await server.search_jobs(site_name=["indeed"], exclude_fields=["description"])
    assert result["cached"] == 1
    assert "description" not in result["jobs"][0]
    cached = find_job("indeed:f69e18c0632fdc3d")
    assert cached["job"] == full["jobs"][0]
