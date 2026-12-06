# backend/

The Sentinel backend: a Python FastAPI service that accepts pull request data
and returns structured security findings. `POST /reviews` runs the LangGraph workflow with placeholder agents and
returns a validated `ReviewReport`.

| Path | What goes here | Primary owners |
| --- | --- | --- |
| `app/api/routes/` | FastAPI routers (HTTP layer only) | Toheeb + Parmeet (#3); demo wiring by Parmeet (#9) |
| `app/schemas/` | Shared Pydantic models and contracts | Ronn + Neel (#7) |
| `app/github/` | GitHub webhook and API integration | Not assigned in Sprint 1 (GitHub intake starts in Sprint 2) |
| `app/workflows/` | LangGraph state, routing and graphs | Neel + Alex (#1) |
| `app/agents/` | Security agents and checks | Neel + Alex (#1) (Sprint 1 placeholder nodes); check definitions by Jin + Behzad (#2) |
| `app/retrieval/` | Repository context ingestion and search | Yug + Nana (#4) |
| `app/services/` | Business logic between API and workflows | Toheeb + Parmeet (#3); API-to-workflow wiring by Parmeet (#9) |
| `app/core/` | Config, logging and shared errors | Toheeb + Parmeet (#3) (env config with Saqib + Ronn (#5)) |
| `tests/unit/`, `tests/integration/` | Tests | Everyone (unit tests with each issue); integration by Parmeet (#9) |

## Run tests

From the repository root, activate your virtual environment and run pytest
from `backend/`:

```bash
source .venv/bin/activate
cd backend
python -m pytest -q
```

The tests run without a server. API tests use `TestClient`; service tests invoke
the graph directly. If you're setting up from scratch, follow the
[onboarding guide](../docs/onboarding/GETTING_STARTED.md) to create an environment
and install the backend dependencies.

## Run a workflow review

`app.services.review_service.build_review_report()` accepts a `PullRequestInput`
and returns a validated `ReviewReport` from the LangGraph workflow. It routes
files to the existing placeholder agents and combines their outputs through
synthesis.

See the [review service guide](app/services/README.md) for a runnable fixture
example, expected output, test commands, and the remaining API integration work.
The example runs locally without an HTTP server or GitHub credentials. Its
findings demonstrate the workflow; the placeholder agents do not analyze code.

## Reproduce the end-to-end API demo

This demo needs no GitHub credentials, LLM keys, or external services. The
placeholder agents report changed files without analyzing their contents.

From the repository root, after installing the backend dependencies:

```bash
source .venv/bin/activate
cd backend
python -m uvicorn app.main:app --reload
```

Leave the server running. In a second terminal, from the repository root:

```bash
curl --fail-with-body -sS http://127.0.0.1:8000/health
curl --fail-with-body -sS http://127.0.0.1:8000/reviews \
  -H 'Content-Type: application/json' \
  --data-binary @backend/tests/integration/fixtures/sample_pr.json
```

Expect HTTP `200` and a JSON report containing these values (other fields,
including the generated timestamp, findings, and finding IDs, are also returned):

```json
{
  "pr_number": 42,
  "repo_url": "https://github.com/example/demo",
  "commit_sha": "def456",
  "agents_run": ["dependency", "cicd", "release"],
  "agents_failed": [],
  "agents_partial": [],
  "requires_human_review": false
}
```

The report contains four distinct low-severity, zero-confidence placeholder
findings: dependency findings for `package.json` and `web/package.json`, a CI/CD
finding for `.github/workflows/ci.yml`, and a release finding for `Dockerfile`.
`README.md` is ignored. Agent list order should not be relied on. Each finding
includes `check_id`, `subject`, evidence, and a computed stable `id`.

You can also paste the fixture into `POST /reviews` in the
[interactive API docs](http://127.0.0.1:8000/docs). Unrelated files yield empty
`agents_run` and `findings` lists; missing required fields yield HTTP `422`.
Empty findings indicate no selected checks, not a security guarantee.

To verify the same HTTP-to-workflow path without starting a server, run from
`backend/` with the environment active:

```bash
python -m pytest -q tests/integration/test_end_to_end.py
```

## Imports

Run Python commands from inside `backend/` so the `app` package is importable:

```python
from app.schemas import ...
```
