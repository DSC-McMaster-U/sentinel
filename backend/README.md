# backend/

The Sentinel backend: a Python FastAPI service that accepts pull request data
and returns structured security findings. `POST /reviews` runs the LangGraph workflow (deterministic npm dependency checks;
CI/CD and release placeholders) and returns a validated `ReviewReport`.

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
files to the dependency agent, which checks npm diffs, and the CI/CD and
release placeholder agents, then combines their outputs through synthesis.

See the [review service guide](app/services/README.md) for a runnable fixture
example, expected output, test commands, and the remaining API integration work.
The example runs locally without an HTTP server or GitHub credentials. Its
dependency finding comes from a real check; the CI/CD and release placeholders
do not analyze code.

## Reproduce the end-to-end API demo

This demo needs no GitHub credentials, LLM keys, or external services. The
dependency agent inspects npm diffs. The CI/CD and release agents report
changed files using placeholders.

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
  "requires_human_review": true
}
```

The report contains a medium-severity DEP-001 finding for `crossenv` in
`package.json`, a medium-severity CICD-001 finding for `permissions: write-all`
in `.github/workflows/ci.yml`, and a low-severity placeholder finding for
`Dockerfile`. The routine dependency bump in
`web/package.json` yields an empty result. Routing skips `README.md`.
Each finding includes `check_id`, `subject`, evidence, and a stable `id`.

You can also paste the fixture into `POST /reviews` in the
[interactive API docs](http://127.0.0.1:8000/docs). Unrelated files yield empty
`agents_run` and `findings` lists; missing required fields yield HTTP `422`.
A routed agent can also return an empty findings list when its checks find no match.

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

## GitHub webhook receiver (#30)

`POST /webhooks/github` receives GitHub deliveries. It verifies the signature over raw request bytes before inspecting the event or parsing JSON. For supported PR events it calls `fetch_pull_request` to retrieve metadata and changed files and normalize them into `PullRequestInput`.

Supported `pull_request` actions:

- `opened`: a new PR.
- `synchronize`: the PR head branch was updated.
- `reopened`: a closed PR was reopened.

Other event types (including `ping`) and other PR actions are acknowledged with `200` and ignored without calling intake.They still require a valid signature.

### Local setup

From the repository root, activate the virtual environment and install both the backend dependencies and the local MCP package. Intake imports `sentinel_mcp` directly; a separate running MCP server is not needed.

```bash
source .venv/bin/activate
python -m pip install -r backend/requirements.txt ./mcp-server
export GITHUB_WEBHOOK_SECRET='local-development-secret'
cd backend
python -m uvicorn app.main:app --reload
```

This secret is only an example for local tests. For actual GitHub deliveries, configure a random secret in the backend environment and the identical value in GitHub's webhook Secret field. Configure the delivery URL as
`https://YOUR-PUBLIC-HOST/webhooks/github`, content type as JSON, and subscribe to pull request events. GitHub cannot deliver to your machine's localhost address; use a publicly reachable deployment or development tunnel for real deliveries. Webhook registration is a setup step, not performed by this endpoint.

The backend does not automatically load `.env`. Export variables before starting
the server or inject them through your deployment environment. Never commit real
secrets. `GITHUB_TOKEN` is separate from the webhook secret: it is optional for
public PR retrieval and required for private repositories that need authentication.
Its repository access must include the read permissions needed by intake.
See [environment variables](../docs/onboarding/ENVIRONMENT_VARIABLES.md) and
[Docker setup](../infrastructure/docker/README.md).

### Send a signed local request

Keep the backend running. In a second terminal, activate the same environment,
export the same development secret, and run this script with Python. Set
`repository` and `number` to an existing accessible PR. This makes real read-only
GitHub API requests; it needs network access and may be subject to rate limits.

```python
import hmac
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

repository = "OWNER/REPO"  # Replace with your test repository.
number = 42  # Replace with an existing PR number.
body = json.dumps({
    "action": "opened",
    "number": number,
    "repository": {"full_name": repository},
}).encode("utf-8")
signature = "sha256=" + hmac.new(
    os.environ["GITHUB_WEBHOOK_SECRET"].encode("utf-8"), body, "sha256"
).hexdigest()
request = Request(
    "http://127.0.0.1:8000/webhooks/github",
    data=body,
    headers={
        "Content-Type": "application/json",
        "X-GitHub-Event": "pull_request",
        "X-Hub-Signature-256": signature,
    },
    method="POST",
)
try:
    with urlopen(request) as response:
        print(response.status, response.read().decode())
except HTTPError as error:
    print(error.code, error.read().decode())
```

Always sign and send the exact same bytes. Reformatting JSON after signing changes
the signature. The header must be `sha256=` followed by 64 hexadecimal characters.
The helper uses HMAC-SHA256 and constant-time comparison. An unsigned request from
Swagger's **Try it out** will fail verification even if the JSON is otherwise valid.

### Payload and responses

For supported actions the body must be a JSON object containing a nonempty string
`action`, a strictly positive integer `number` (strings and booleans are rejected),
and `repository.full_name` shaped as `owner/repo`. Extra GitHub fields are ignored.
Unsupported actions are filtered before repository/PR schema validation.

Successful retrieval returns:

```json
{"status": "received", "repository": "OWNER/REPO", "pr_number": 42}
```

Ignored deliveries return one of:

```json
{"status": "ignored", "reason": "unsupported_event"}
```

```json
{"status": "ignored", "reason": "unsupported_action"}
```

| HTTP status | Meaning |
| --- | --- |
| `200` | PR retrieval completed, or event/action intentionally ignored |
| `400` | Missing/empty `X-GitHub-Event`, or malformed JSON for a PR event |
| `403` | Missing, malformed, or incorrect signature |
| `422` | PR payload is not an object, action is missing/invalid, or supported PR fields fail validation |
| `502` | GitHub intake failed, including inaccessible PRs, authentication, rate limits, or upstream failures |
| `503` | `GITHUB_WEBHOOK_SECRET` is unset or empty |

Secret configuration is checked first. A missing secret therefore produces `503`
even if the request is also missing its signature. Error responses contain a
`detail` field; upstream failure details are not echoed to callers.

`received` means intake finished. The fetched PR exists only in request memory:
this route does not persist it, enqueue work, invoke the review workflow, publish
findings, or change GitHub repositories. Workflow/storage handoff is separate
integration work. Do not log secrets, signatures, or full request bodies.

### Automated tests

From `backend/` with the environment active:

```bash
python -m pytest -q tests/unit/test_webhook_signature.py tests/unit/test_github_webhook.py
```

These tests run offline without a live server or real credentials. Signature tests
exercise the helper. Endpoint tests use the real verifier with a fake secret and
mock the adapter and intake. They cover supported actions, exact-byte verification,
missing/invalid signatures and configuration, malformed payloads, ignored events
and actions, correct intake arguments, sanitized upstream errors, and client cleanup.

Run the full backend suite with `python -m pytest -q`.
