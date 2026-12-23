"""Evidence-only extraction from job descriptions. No invented hours or pay."""

from __future__ import annotations

import re

_PAY = re.compile(
    r"(?:\$\s*\d[\d,]*(?:\.\d{1,2})?\s*(?:-|to|–)\s*\$?\s*\d[\d,]*(?:\.\d{1,2})?\s*(?:/\s*(?:hr|hour|year|yr)|per\s+(?:hour|year))?"
    r"|\$\s*\d[\d,]*(?:\.\d{1,2})?\s*(?:/\s*(?:hr|hour|year|yr)|per\s+(?:hour|year)))",
    re.IGNORECASE,
)
_SCHEDULE = re.compile(
    r"\b(?:schedule|shift|hours? per week|weekly hours?|weekends?|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"flexible hours?|availability|overnight|evenings?|mornings?)\b",
    re.IGNORECASE,
)


def evidence(description: str | None) -> dict[str, list[str]]:
    if not description:
        return {"pay_evidence": [], "schedule_evidence": []}
    lines = [
        re.sub(r"\s+", " ", line).strip(" -*#\t")
        for line in description.splitlines()
    ]
    pay = []
    schedule = []
    for line in lines:
        if not line or len(line) > 450:
            continue
        if _PAY.search(line) and line not in pay:
            pay.append(line)
        if _SCHEDULE.search(line) and line not in schedule:
            schedule.append(line)
    return {"pay_evidence": pay[:5], "schedule_evidence": schedule[:12]}


def enrich(job: dict) -> dict:
    return {**job, **evidence(job.get("description"))}


def compact_job(job: dict) -> dict:
    fields = (
        "id", "site", "title", "company", "location", "date_posted",
        "job_type", "job_url", "job_url_direct", "interval",
        "min_amount", "max_amount", "currency", "is_remote",
        "pay_evidence", "schedule_evidence",
    )
    return {name: job.get(name) for name in fields}
