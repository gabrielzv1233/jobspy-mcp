"""Persistent cache of full JobSpy records, keyed by their board identifiers."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def cache_path() -> Path:
    return Path(
        os.environ.get(
            "JOBSPY_CACHE_PATH",
            str(Path.home() / ".cache" / "jobspy-mcp" / "jobs.sqlite3"),
        )
    ).expanduser()


def job_key(job: dict) -> str | None:
    identifier = str(job.get("id") or "")
    if identifier.startswith("in-"):
        return "indeed:" + identifier[3:].lower()
    if identifier.startswith("li-"):
        return "linkedin:" + identifier[3:]

    url = job.get("job_url")
    if not isinstance(url, str):
        return None
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if host in {"indeed.com", "www.indeed.com"}:
        key = (parse_qs(parsed.query).get("jk") or parse_qs(parsed.query).get("vjk") or [None])[0]
        if key and len(key) == 16 and all(c in "0123456789abcdefABCDEF" for c in key):
            return "indeed:" + key.lower()
    return None


def _connection() -> sqlite3.Connection:
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            job_key TEXT PRIMARY KEY,
            record TEXT NOT NULL,
            cached_at TEXT NOT NULL
        )
    """)
    return db


def save_jobs(jobs: list[dict]) -> int:
    entries = []
    now = datetime.now(timezone.utc).isoformat()
    for job in jobs:
        key = job_key(job)
        if key:
            entries.append((key, json.dumps(job, default=str), now))
    if not entries:
        return 0
    with _connection() as db:
        db.executemany("""
            INSERT INTO jobs(job_key, record, cached_at)
            VALUES (?, ?, ?)
            ON CONFLICT(job_key) DO UPDATE SET
                record=excluded.record,
                cached_at=excluded.cached_at
        """, entries)
    return len(entries)


def find_job(key: str) -> dict | None:
    with _connection() as db:
        result = db.execute(
            "SELECT record, cached_at FROM jobs WHERE job_key = ?", (key,)
        ).fetchone()
    if result is None:
        return None
    return {
        "job": json.loads(result[0]),
        "cached_at": result[1],
        "source": "jobspy-cache",
        "freshness": "The listing may have changed since it was cached.",
    }
