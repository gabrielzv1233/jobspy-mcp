from __future__ import annotations

import asyncio
import sqlite3
from typing import Annotated, Optional

from mcp.server.fastmcp import FastMCP

from jobspy_mcp.serializer import dataframe_to_json_records
from jobspy_mcp.cache import find_job, save_jobs
from jobspy_mcp.resolver import InvalidJobURL, canonical_job_url, fetch_job_page

mcp = FastMCP(
    name="jobspy-mcp",
    instructions=(
        "Search for jobs across LinkedIn, Indeed, Glassdoor, ZipRecruiter, "
        "Google, Bayt, Naukri, and BDJobs. Use search_jobs to query job boards "
        "and list_job_sites to see available sources. Use get_job_by_url "
        "for individual job links; Indeed job pages may be blocked unless cached."
    ),
)


@mcp.tool(
    name="list_job_sites",
    description=(
        "Returns the list of job board site names that can be passed to search_jobs. "
        "Call this first if you are unsure which sites to target."
    ),
)
def list_job_sites() -> dict:
    """List all supported job board sites."""
    return {
        "sites": [
            "linkedin",
            "indeed",
            "zip_recruiter",
            "glassdoor",
            "google",
            "bayt",
            "naukri",
            "bdjobs",
        ],
        "notes": {
            "zip_recruiter": "US and Canada only",
            "glassdoor": "Requires country_indeed parameter for non-US searches",
            "indeed": "Requires country_indeed parameter for non-US searches",
            "bayt": "Middle East focused",
            "naukri": "India focused",
            "bdjobs": "Bangladesh focused",
            "linkedin": "Rate limiting applies; proxies recommended for large searches",
        },
    }


@mcp.tool(
    name="search_jobs",
    description=(
        "Search for jobs across one or more job boards using JobSpy. "
        "Returns all available job metadata and full descriptions by default. "
        "At least search_term or location should be provided for useful results."
    ),
)
async def search_jobs(
    site_name: Annotated[
        list[str],
        "Job board(s) to search. Use list_job_sites for valid values. "
        "Default searches LinkedIn and Indeed.",
    ] = ["linkedin", "indeed"],
    search_term: Annotated[
        Optional[str],
        "Job title or keywords to search for, e.g. 'software engineer'.",
    ] = None,
    google_search_term: Annotated[
        Optional[str],
        "Search term specifically for Google Jobs (overrides search_term for Google).",
    ] = None,
    location: Annotated[
        Optional[str],
        "City, state, or country to search in, e.g. 'San Francisco, CA'.",
    ] = None,
    results_wanted: Annotated[
        int,
        "Number of results to return per site (default 15).",
    ] = 15,
    hours_old: Annotated[
        Optional[int],
        "Filter to jobs posted within this many hours. None means no filter. "
        "Note: cannot combine with job_type or easy_apply on Indeed.",
    ] = None,
    job_type: Annotated[
        Optional[str],
        "One of: fulltime, parttime, internship, contract. None means all types.",
    ] = None,
    is_remote: Annotated[
        bool,
        "If True, filter for remote jobs only.",
    ] = False,
    distance: Annotated[
        int,
        "Search radius in miles from the specified location (default 50).",
    ] = 50,
    country_indeed: Annotated[
        str,
        "Country for Indeed and Glassdoor searches (default 'usa'). "
        "Examples: 'uk', 'canada', 'australia', 'india'.",
    ] = "usa",
    easy_apply: Annotated[
        Optional[bool],
        "If True, filter for Easy Apply / Quick Apply jobs only (LinkedIn/Indeed). "
        "Note: cannot combine with hours_old on LinkedIn.",
    ] = None,
    fetch_description: Annotated[
        bool,
        "If True, fetch full job descriptions on every site that supports it "
        "(slower, more requests; enabled by default).",
    ] = True,
    linkedin_fetch_description: Annotated[
        bool,
        "Deprecated: use fetch_description. Treated as fetch_description=True.",
    ] = False,
    linkedin_company_ids: Annotated[
        Optional[list[int]],
        "Restrict LinkedIn results to these LinkedIn company ids.",
    ] = None,
    enforce_annual_salary: Annotated[
        bool,
        "If True, convert hourly/monthly salaries to annual amounts.",
    ] = False,
    offset: Annotated[
        int,
        "Pagination offset — skip this many results before returning.",
    ] = 0,
    description_format: Annotated[
        str,
        "Format for job descriptions: 'markdown', 'html' or 'plain'.",
    ] = "markdown",
    proxies: Annotated[
        Optional[list[str]],
        "List of proxy URLs to rotate through, e.g. ['http://user:pass@host:port']. "
        "Recommended for LinkedIn to avoid rate limiting.",
    ] = None,
    user_agent: Annotated[
        Optional[str],
        "Override the HTTP User-Agent sent to job boards.",
    ] = None,
    exclude_fields: Annotated[
        Optional[list[str]],
        "Job fields to omit from the response, e.g. ['description', 'company_logo']. "
        "The cache retains the complete record.",
    ] = None,
    cache_results: Annotated[
        bool,
        "Store returned job records in the persistent SQLite cache (default True).",
    ] = True,
) -> dict:
    """Search jobs across multiple job boards."""
    kwargs: dict = {
        "site_name": site_name,
        "search_term": search_term,
        "google_search_term": google_search_term,
        "location": location,
        "results_wanted": results_wanted,
        "hours_old": hours_old,
        "job_type": job_type,
        "is_remote": is_remote,
        "distance": distance,
        "country_indeed": country_indeed,
        "easy_apply": easy_apply,
        # jobspy 1.2.0 deprecated linkedin_fetch_description; fold it in
        "fetch_description": fetch_description or linkedin_fetch_description,
        "linkedin_company_ids": linkedin_company_ids,
        "enforce_annual_salary": enforce_annual_salary,
        "offset": offset,
        "description_format": description_format,
        "proxies": proxies,
        "user_agent": user_agent,
        "verbose": 0,
    }

    try:
        df = await asyncio.to_thread(_run_scrape, kwargs)
        records = dataframe_to_json_records(df)
        cached = 0
        cache_warning = None
        if cache_results:
            try:
                cached = await asyncio.to_thread(save_jobs, records)
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                cache_warning = f"Job cache unavailable: {exc}"
        excluded = set(exclude_fields or [])
        returned = [
            {k: v for k, v in job.items() if k not in excluded}
            for job in records
        ]
        result = {"total": len(records), "jobs": returned, "cached": cached}
        if cache_warning:
            result["cache_warning"] = cache_warning
        return result
    except Exception as exc:
        return {
            "error": type(exc).__name__,
            "message": str(exc),
            "total": 0,
            "jobs": [],
        }


def _run_scrape(kwargs: dict):
    from jobspy import scrape_jobs

    # Strip None values so JobSpy applies its own defaults
    clean_kwargs = {k: v for k, v in kwargs.items() if v is not None}
    return scrape_jobs(**clean_kwargs)


@mcp.tool(
    name="get_job_by_url",
    description=(
        "Resolve an individual Indeed, LinkedIn, or FedEx job posting URL. "
        "Returns all available job metadata and description in one record. "
        "Previously searched Indeed jobs are returned from persistent cache "
        "because direct Indeed listing pages may return 401/403. "
        "Uncached URLs use an allowlisted HTTP fetch; no guarantee of availability."
    ),
)
async def get_job_by_url(
    url: Annotated[str, "Public Indeed, LinkedIn, or FedEx HTTPS job URL."],
    exclude_fields: Annotated[
        Optional[list[str]],
        "Job fields to omit from the response, e.g. ['description'].",
    ] = None,
) -> dict:
    try:
        canonical, key = canonical_job_url(url)
    except (InvalidJobURL, ValueError) as exc:
        return {"url": url, "error": str(exc)}

    cached = None
    if key:
        try:
            cached = await asyncio.to_thread(find_job, key)
        except (OSError, ValueError, sqlite3.Error):
            pass

    result = (
        {"url": canonical, **cached}
        if cached else await asyncio.to_thread(fetch_job_page, canonical)
    )
    if "job" in result:
        excluded = set(exclude_fields or []) | {"pay_evidence", "schedule_evidence"}
        result["job"] = {k: v for k, v in result["job"].items() if k not in excluded}
    elif key and key.startswith("indeed:"):
        result["hint"] = (
            "Indeed blocks direct job-page requests. Search with search_jobs "
            "and fetch_description=True to cache the listing by its job key."
        )
    return result
