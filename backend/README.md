# backend/

The Sentinel backend: a Python FastAPI service that accepts pull request data
and returns structured security findings. The review service can run the
LangGraph workflow; `POST /reviews` currently uses the original mock review
function while API-to-workflow integration is completed in #9.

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

## Try the API manually (optional)

From `backend/` with the same environment active:

```bash
python -m uvicorn app.main:app --reload
```

In the [interactive API docs](http://127.0.0.1:8000/docs), use **Try it out**
on either endpoint:

- `GET /health` returns `200` with `{"status":"ok"}`.
- For `POST /reviews`, paste the
  [sample PR JSON](../docs/architecture/CONTRACTS.md#pullrequestinput).
  Expect `200` with one mock dependency finding for `package.json`.

**Or use `curl`.** Leave the server running and open a second terminal.
Save the sample PR JSON linked above as `sample_pr.json` in that terminal's
current directory, then run:

```bash
curl -i http://127.0.0.1:8000/health
curl -i -X POST http://127.0.0.1:8000/reviews \
  -H 'Content-Type: application/json' \
  --data-binary @sample_pr.json
```

## Imports

Run Python commands from inside `backend/` so the `app` package is importable:

```python
from app.schemas import ...
```
