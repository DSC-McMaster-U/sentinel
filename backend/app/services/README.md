# backend/app/services/

Application logic that sits between the API routes and the workflow, GitHub and persistence layers. For example, a review service might start a workflow run and assemble the report.

Keep services independent of FastAPI (no `Request` objects) so they are easy to unit test.

**Primary owners:** Toheeb + Parmeet (#3). Parmeet (#9). Parmeet (#14) adds the API-to-workflow wiring for the demo.

## Pull request intake (#14)

`pull_request_intake.fetch_pull_request(adapter, repository, pull_number)` returns
a validated `PullRequestInput` for a repository in `owner/repo` format and a
positive PR number. Repository and PR metadata are fetched concurrently, followed
by changed files. The PR's `changed_files` count is forwarded as
`expected_file_count` so the adapter can detect incomplete file retrieval.
Normalization is handled by [`../github/normalization.py`](../github/normalization.py).

### Setup and usage

With your backend Python environment activated, install the adapter package from
`backend/`:

```bash
python -m pip install -e ../mcp-server
```

The adapter reads `GITHUB_TOKEN` from the environment when no explicit token is
provided. Never commit or log tokens. Intake only reads from GitHub.

Paste this command into your terminal from `backend/` with the backend
environment active. It fetches Sentinel PR #13 and prints the normalized JSON.

```bash
python - <<'PY'
import asyncio

from sentinel_mcp.adapters import GitHubAdapter

from app.services.pull_request_intake import fetch_pull_request


async def main():
    async with GitHubAdapter() as adapter:
        pr = await fetch_pull_request(
            adapter, "DSC-McMaster-U/sentinel", 13
        )
        print(pr.model_dump_json(indent=2))


asyncio.run(main())
PY
```

The caller owns the adapter's lifetime. Using `async with` closes its HTTP client;
the service does not close an adapter supplied by its caller. Direct adapter use
requires no running MCP server.

### Errors

Adapter exceptions propagate unchanged, including `GitHubInvalidInputError`,
`GitHubNotFoundError`, `GitHubAuthError`, `GitHubRateLimitError` and
`GitHubUpstreamError`. Incomplete file retrieval also raises `GitHubUpstreamError`.
The service translates normalization `KeyError`, `TypeError` and Pydantic
`ValidationError` into `GitHubUpstreamError`, preserving the original exception
through `__cause__`.

Callers can import these errors from `sentinel_mcp.adapters`. API routes should
translate exceptions into appropriate HTTP responses; the service stays
independent of FastAPI.

### Tests

From `backend/`, with backend dependencies and the adapter package installed:

```bash
python -m pytest tests/unit/test_pull_request_intake.py tests/integration/test_github_intake.py
```

Unit tests use a fake adapter. Integration tests use the real adapter with a mock
HTTP transport. Neither requires GitHub access or a real token.
