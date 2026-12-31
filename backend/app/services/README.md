# backend/app/services/

Application logic that sits between the API routes and the workflow, GitHub and persistence layers. The review service runs the review workflow and returns a structured report.

Keep services independent of FastAPI (no `Request` objects) so they are easy to unit test.

**Primary owners:** Toheeb + Parmeet (#3). Parmeet (#14) adds pull request intake, and Neel + Parmeet (#9) add the API-to-workflow wiring for the demo.

## Review entry points

Both functions in [review_service.py](review_service.py) accept a validated
`PullRequestInput` and return a `ReviewReport`.

| Function | Behavior | Current callers |
| --- | --- | --- |
| `build_review_report(pull_request)` | Runs LangGraph intake, the selected agents (npm dependency checks; CI/CD and release placeholders), and synthesis; validates the final report | `POST /reviews`, service tests, and HTTP integration tests |
| `build_mock_review_report(pull_request)` | Returns one sample dependency finding when the root `package.json` appears in the submitted file list | The evaluation harness's default runner |

`build_review_report()` compiles the graph once when the module is imported and
invokes it with the new PR on each call. The graph has no checkpointer, so calls
do not retain earlier review state. The report keeps the repository URL, PR
number, and reviewed head SHA. Workflow exceptions and report validation errors
propagate to the caller.

The [workflow documentation](../workflows/README.md) describes routing rules and
how outputs are combined. The dependency agent runs the deterministic DEP-001
to DEP-003 checks on npm manifest and lockfile patches, so it returns findings
only when a check matches; a missing or malformed patch marks it `partial`. The
CI/CD and release placeholder agents produce one finding per selected file, with
a stable ID, low severity, and zero confidence, without inspecting contents. If
no files match the routing rules, the report has empty `agents_run` and
`findings` lists; that indicates no coverage for the submitted changes.

## Run the service locally

Install the [backend dependencies](../../../docs/onboarding/GETTING_STARTED.md#install-and-run-the-backend-checks),
activate the virtual environment, and run this from `backend/`:

```bash
python - <<'PY'
from pathlib import Path

from app.schemas import PullRequestInput
from app.services.review_service import build_review_report

fixture = Path("../evaluation/fixtures/risky/dep-new-package-install-script.json")
pull_request = PullRequestInput.model_validate_json(fixture.read_text(encoding="utf-8"))
report = build_review_report(pull_request)
print(report.model_dump_json(indent=2))
PY
```

The report has PR number `203`, `agents_run: ["dependency"]`, and one low-severity
DEP-002 finding on `package-lock.json`: the new `sentinel-fixture-telemetry`
entry declares `hasInstallScript: true`. The finding includes `check_id`,
`subject`, and a computed `id`. This example exercises the
service in-process and needs no running HTTP server or GitHub credentials.

## Verification

From `backend/`, with the virtual environment active:

```bash
python -m pytest -q tests/unit/test_review_service.py
ruff check .
python -m pytest -q
```

The service tests use the actual graph, the real dependency agent with npm
patches, the CI/CD and release placeholders, and synthesis. They
cover routing across all three agents, distinct findings for separate files,
PR metadata, JSON round trips, empty results, and independence between calls.

## HTTP API integration (#9)

`POST /reviews` validates the request as `PullRequestInput`, calls
`build_review_report()`, and returns the resulting `ReviewReport`. The legacy
`build_mock_review_report()` remains available for the evaluation harness.

See the [backend demo instructions](../../README.md#reproduce-the-end-to-end-api-demo)
for the sample fixture, curl request, and expected output. The HTTP integration
tests in `tests/integration/test_end_to_end.py` use the actual graph, the real
dependency agent, the CI/CD and release placeholders, and synthesis without
mocking the service.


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
