# jobspy-mcp

MCP server wrapping [JobSpy](https://github.com/speedyapply/JobSpy) to search LinkedIn, Indeed, Glassdoor, ZipRecruiter, Google Jobs, Bayt, Naukri, and BDJobs from any MCP-compatible AI client.

## Quick Start

Run directly with `uvx` (stdio, default):

```bash
uvx jobspy-mcp
```

Or with SSE / HTTP transports:

```bash
uvx jobspy-mcp --transport sse                        # SSE on 127.0.0.1:8000
uvx jobspy-mcp --transport streamable-http            # HTTP on 127.0.0.1:8000
uvx jobspy-mcp --transport sse --host 0.0.0.0 --port 9000
```

Or install globally:

```bash
pip install jobspy-mcp
jobspy-mcp
```

### CLI Options

| Flag | Default | Description |
|------|---------|-------------|
| `--transport` | `stdio` | `stdio`, `sse`, or `streamable-http` |
| `--host` | `127.0.0.1` | Bind host (SSE/HTTP only) |
| `--port` | `8000` | Bind port (SSE/HTTP only) |

## Claude Desktop Configuration

Add to `~/.config/claude/claude_desktop_config.json` (Linux/macOS):

```json
{
  "mcpServers": {
    "jobspy": {
      "command": "uvx",
      "args": ["jobspy-mcp"]
    }
  }
}
```

On Windows: `%APPDATA%\Claude\claude_desktop_config.json`

## Available Tools

| Tool | Description |
|------|-------------|
| `list_job_sites` | Returns all supported site names with notes |
| `search_jobs` | Search jobs with full available metadata and optionally cache results |\n| `get_job_by_url` | Resolve an Indeed, LinkedIn, or FedEx job URL from cache or public page |

### `search_jobs` Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `site_name` | list[str] | `["linkedin","indeed"]` | Job boards to search |
| `search_term` | str | None | Job title or keywords |
| `google_search_term` | str | None | Search term for Google Jobs specifically |
| `location` | str | None | City, state, or country |
| `results_wanted` | int | 15 | Results per site |
| `hours_old` | int | None | Filter by recency (hours) |
| `job_type` | str | None | fulltime, parttime, internship, contract |
| `is_remote` | bool | False | Remote jobs only |
| `distance` | int | 50 | Search radius in miles |
| `country_indeed` | str | "usa" | Country for Indeed/Glassdoor |
| `easy_apply` | bool | None | Easy Apply filter |
| `fetch_description` | bool | True | Fetch full descriptions on every site that supports it (slower) |
| `linkedin_fetch_description` | bool | False | Deprecated alias for `fetch_description` |
| `linkedin_company_ids` | list[int] | None | Restrict LinkedIn results to these company ids |
| `enforce_annual_salary` | bool | False | Convert hourly/monthly salaries to annual |
| `offset` | int | 0 | Pagination offset |
| `description_format` | str | "markdown" | "markdown", "html" or "plain" |
| `proxies` | list[str] | None | Proxy URLs for rate limit avoidance |
| `user_agent` | str | None | Override the HTTP User-Agent |
| `exclude_fields` | list[str] | None | Omit named job fields from the response, without changing the cache |
| `cache_results` | bool | True | Cache full records for supported boards |

### Supported Sites

| Site | Notes |
|------|-------|
| `linkedin` | Global; proxies recommended for large searches |
| `indeed` | Best scraper; use `country_indeed` for non-US |
| `glassdoor` | Use `country_indeed` for non-US |
| `zip_recruiter` | US and Canada only |
| `google` | Use `google_search_term` for best results |
| `bayt` | Middle East focused |
| `naukri` | India focused |
| `bdjobs` | Bangladesh focused |

## Development

```bash
git clone https://github.com/andrijdavid/jobspy-mcp
cd jobspy-mcp
uv sync --dev
uv run pytest
uv run jobspy-mcp   # starts MCP server on stdio
```
## Fork additions: URL resolver, cache and self-hosting

The `get_job_by_url(url)` MCP tool accepts individual HTTPS job links from
Indeed (`jk` or `vjk`), LinkedIn (`/jobs/view/<id>`) and FedEx Careers.
It looks up Indeed/LinkedIn IDs in a persistent SQLite cache before attempting
a direct request. **Indeed commonly returns HTTP 401/403 for direct job-page
requests.** This fork does not claim to bypass that restriction. To retrieve an
Indeed listing from cache, first discover it with `search_jobs` while
`fetch_description=True`, then call `get_job_by_url` using its link.
If it was not found in a search, the resolver reports that limitation.
A cached listing is historical and should not be treated as a live availability
check.

Both tools return all available job metadata and descriptions without extracting
or guessing wages or schedules. `search_jobs` requests full descriptions by default;
set `fetch_description=False` for faster searches if needed. Both tools accept
`exclude_fields` (for example, `["description", "company_logo"]`) to omit top-level
job fields only from the response. `get_job_by_url` returns a single `job` object
with the available fields from the cache or the public listing. Actual metadata
varies by source; HTML-only pages may expose fewer fields. Full supported records
are cached regardless of exclusions. Disable search caching with `cache_results=False`.

The SQLite path defaults to `~/.cache/jobspy-mcp/jobs.sqlite3`. Override it
with `JOBSPY_CACHE_PATH=/data/jobs.sqlite3`. Do not commit the database to
source control. If you run in Docker, mount a persistent directory.

### Native Docker deployment

```bash
docker compose up -d --build
```

By default the Compose configuration only publishes
`127.0.0.1:9423:9423` on the Docker host. To reach the server from another
machine, change the published bind address and add its actual Host and Origin
to the service's command arguments. For example on a private LAN:

```yaml
ports:
  - "10.10.10.12:9423:9423"
command:
  - jobspy-mcp
  - --transport
  - streamable-http
  - --host
  - 0.0.0.0
  - --port
  - "9423"
  - --allowed-host
  - "10.10.10.12:9423"
  - --allowed-origin
  - "http://10.10.10.12:9423"
```

Then connect MCPHub to `http://10.10.10.12:9423/mcp`.
The additional allowed hosts/origins are explicit to preserve DNS rebinding
protection. This server provides no application-level authentication. Do not
publish the unauthenticated endpoint to the public internet.

The repository's image runs the code from this fork, not PyPI's
`jobspy-mcp==0.2.0`. When replacing an existing deployment, update MCPHub
only if the endpoint URL changes. MCPHub/ChatGPT may need a tool discovery
refresh to see **new tools** or **new parameters**, even when a restart is
sufficient for backend code changes.

### Run tests

```bash
uv sync --dev
uv run pytest -q
```
