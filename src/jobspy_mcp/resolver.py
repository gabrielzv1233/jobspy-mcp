"""Safe, allowlisted resolution of individual public job listing URLs."""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlsplit

import httpx
from bs4 import BeautifulSoup


class InvalidJobURL(ValueError):
    pass


def canonical_job_url(url: str) -> tuple[str, str | None]:
    parsed = urlsplit(url.strip())
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
        or len(url) > 2048
    ):
        raise InvalidJobURL("Only approved HTTPS job URLs are accepted")

    if host in {"indeed.com", "www.indeed.com"}:
        key = (parse_qs(parsed.query).get("jk") or parse_qs(parsed.query).get("vjk") or [None])[0]
        if not key or not re.fullmatch(r"[a-fA-F0-9]{16}", key):
            raise InvalidJobURL("No valid Indeed job key (jk/vjk) in URL")
        key = key.lower()
        return f"https://www.indeed.com/viewjob?jk={key}", f"indeed:{key}"

    if host in {"linkedin.com", "www.linkedin.com"}:
        match = re.fullmatch(r"/jobs/view/(?:[^/]*-)?(\d+)/?", parsed.path)
        if not match:
            raise InvalidJobURL("Expected a LinkedIn /jobs/view/<id> URL")
        return f"https://www.linkedin.com/jobs/view/{match[1]}", f"linkedin:{match[1]}"

    if host == "careers.fedex.com":
        if not re.fullmatch(r"/[a-zA-Z0-9_-]+/job/[a-zA-Z0-9_-]+/?", parsed.path):
            raise InvalidJobURL("Unrecognized FedEx job URL")
        return f"https://careers.fedex.com{parsed.path}", None

    raise InvalidJobURL("Unsupported job board. Supported: Indeed, LinkedIn, FedEx")


def _job_postings(node: object):
    if isinstance(node, list):
        for child in node:
            yield from _job_postings(child)
    elif isinstance(node, dict):
        kinds = node.get("@type", [])
        if kinds == "JobPosting" or (isinstance(kinds, list) and "JobPosting" in kinds):
            yield node
        else:
            for child in node.values():
                if isinstance(child, (dict, list)):
                    yield from _job_postings(child)


def fetch_job_page(url: str) -> dict:
    """Fetch only canonical, known public hostnames. No redirect/proxy forwarding."""
    try:
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
            with client.stream("GET", url, headers={"User-Agent": "Mozilla/5.0"}) as response:
                if response.status_code != 200:
                    return {"error": f"HTTP {response.status_code}", "url": url}
                chunks = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > 2_000_000:
                        return {"error": "Page exceeds 2 MB limit", "url": url}
                    chunks.append(chunk)
        soup = BeautifulSoup(b"".join(chunks), "html.parser")
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                payload = json.loads(script.get_text())
            except ValueError:
                continue
            for data in _job_postings(payload):
                description = BeautifulSoup(
                    str(data.get("description") or ""), "html.parser"
                ).get_text("\n", strip=True)
                return {
                    "url": url,
                    "source": "jobposting-jsonld",
                    "job": {**data, "description": description},
                }

        description = soup.select_one(
            "#jobDescriptionText, .show-more-less-html__markup"
        )
        if description:
            title = soup.find("h1")
            return {
                "url": url,
                "source": "html",
                "job": {
                    "title": title.get_text(" ", strip=True) if title else None,
                    "description": description.get_text("\n", strip=True),
                    "job_url": url,
                },
            }
        return {"error": "No job description found or access blocked", "url": url}
    except (httpx.HTTPError, ValueError) as exc:
        return {"error": str(exc), "url": url}
