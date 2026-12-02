# backend/app/services/

Application logic that sits between the API routes and the workflow, GitHub and persistence layers. The review service runs the review workflow and returns a structured report.

Keep services independent of FastAPI (no `Request` objects) so they are easy to unit test.

**Primary owners:** Toheeb + Parmeet (#3). Parmeet (#9) adds the API-to-workflow wiring for the demo.

## Review entry points

Both functions in [review_service.py](review_service.py) accept a validated
`PullRequestInput` and return a `ReviewReport`.

| Function | Behavior | Current callers |
| --- | --- | --- |
| `build_review_report(pull_request)` | Runs LangGraph intake, the selected Dependency/CI/CD/Release placeholder agents, and synthesis; validates the final report | Service tests; ready for API integration in #9 |
| `build_mock_review_report(pull_request)` | Returns one sample dependency finding when the root `package.json` appears in the submitted file list | `POST /reviews` and the evaluation harness's default runner |

`build_review_report()` compiles the graph once when the module is imported and
invokes it with the new PR on each call. The graph has no checkpointer, so calls
do not retain earlier review state. The report keeps the repository URL, PR
number, and reviewed head SHA. Workflow exceptions and report validation errors
propagate to the caller.

The [workflow documentation](../workflows/README.md) describes routing rules and
how outputs are combined. Each selected placeholder agent produces one finding
per selected file, with a stable ID, low severity, and zero confidence. These
agents do not inspect file contents or patches. If no files match the routing
rules, the report has empty `agents_run` and `findings` lists; that indicates no
coverage for the submitted changes.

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

The report has PR number `203`, `agents_run: ["dependency"]`, and two placeholder
findings: one for `package.json` and one for `package-lock.json`. Both findings
include `check_id`, `subject`, and a computed `id`. This example exercises the
service in-process and needs no running HTTP server or GitHub credentials.

## Verification

From `backend/`, with the virtual environment active:

```bash
python -m pytest -q tests/unit/test_review_service.py
ruff check .
python -m pytest -q
```

The service tests use the actual graph, placeholder agents, and synthesis. They
cover routing across all three agents, distinct findings for separate files,
PR metadata, JSON round trips, empty results, and independence between calls.

## API integration follow-up (#9)

`POST /reviews` still calls `build_mock_review_report()`. To complete the HTTP
path, update `app/api/routes/reviews.py` to import and call
`build_review_report()`, retaining its `PullRequestInput` request and
`ReviewReport` response models. Add an HTTP integration test using the actual
workflow and document a reproducible sample request and response.

The old mock entry point remains available to the evaluation harness. The
service tests verify the service-to-workflow path; the full HTTP demo is still
pending.
