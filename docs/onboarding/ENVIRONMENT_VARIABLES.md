# Environment Variables

Sentinel reads its local configuration from environment variables. The full list lives in the root [`.env.example`](../../.env.example). This page explains what each one is for and whether you need it.

## Short version

**You don't need a `.env` file to run the backend tests or the mock review API in Sprint 1.** Nothing in the unit tests reads one.

The GitHub adapter, used by both the MCP server and backend PR intake, optionally reads `GITHUB_TOKEN`. The backend requires `GITHUB_WEBHOOK_SECRET` when verifying webhook deliveries.

## Setup

```bash
cp .env.example .env              # macOS / Linux
Copy-Item .env.example .env       # Windows PowerShell
```

- **Never commit `.env`.** It is gitignored. See [SECURITY.md](../../SECURITY.md).
- Every value in `.env.example` is a placeholder. Never put a real secret in `.env.example`.
- Never put a secret in a variable that starts with `NEXT_PUBLIC_`. Next.js sends those to the browser.

## Reference

"Read by code" means a line of code on `main` reads the variable. Status is current as of the date this page was written, so check the code if it matters.

| Variable | Example value | Used by | Needed in Sprint 1? | Read by code? |
| --- | --- | --- | --- | --- |
| `APP_ENV` | `development` | Backend | No | No |
| `LOG_LEVEL` | `INFO` | Backend | No | No |
| `BACKEND_HOST` | `127.0.0.1` | Backend | No | No |
| `BACKEND_PORT` | `8000` | Backend | No | No |
| `MCP_SERVER_URL` | `http://localhost:8001/mcp` | Backend (MCP client) | No | No |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000` | Frontend | No | No |
| `DATABASE_URL` | `postgresql://sentinel:change-me@localhost:5432/sentinel` | Backend | No | No |
| `GITHUB_TOKEN` | *(empty)* | MCP server and backend intake | Optional | Yes (shared GitHub adapter) |
| `GITHUB_WEBHOOK_SECRET` | *(empty)* | Backend | No | Yes |
| `LLM_API_KEY` | *(empty)* | Agents | No | No |

## What each variable does

### Application

- **`APP_ENV`**: meant to tell the app whether it is running locally or deployed. Not read yet.
- **`LOG_LEVEL`**: how much the backend logs. When logging is added, use a standard Python level: `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. Not read yet.

### Backend (FastAPI)

- **`BACKEND_HOST`**, **`BACKEND_PORT`**: where the backend listens. The backend does not read these yet. When you start it by hand it uses uvicorn's defaults, `127.0.0.1` and port `8000` (the dev Dockerfile in `infrastructure/docker/` passes `--host 0.0.0.0` and uses `${PORT:-8000}` as the port instead):

  ```bash
  cd backend
  python -m uvicorn app.main:app --reload
  ```

  To use a different port for now, pass it to uvicorn (`--port 8010`).

### MCP server

- **`MCP_SERVER_URL`**: the address a client would use to reach the MCP server over HTTP. In Sprint 1 the MCP server runs over **stdio** (`mcp.run(transport="stdio")`), so there is no URL to connect to and nothing reads this variable. It will matter only if the server is later served over HTTP, for example as its own Cloud Run service.

### Frontend (Next.js)

- **`NEXT_PUBLIC_API_BASE_URL`**: the backend address the browser calls. It must match wherever the backend is running. The frontend app has not been initialized yet.

### Database

- **`DATABASE_URL`**: connection string for PostgreSQL. Postgres is not used in Sprint 1. The password in the example (`change-me`) is a placeholder. Use your own for a real database and never commit it.

### GitHub

- **`GITHUB_TOKEN`**: optional token the shared GitHub adapter sends with GitHub API calls from the MCP server or backend PR intake.
  - **Without it**, public repositories still work, but GitHub applies its lower unauthenticated rate limit.
  - **With it**, you get a higher rate limit and can read private repositories you have access to.
  - Use a fine-grained personal access token with **read-only** access and only the repositories you need. Do not reuse a token that can write.
  - MCP and webhook endpoint tests mock GitHub, so they pass without a token.
- **`GITHUB_WEBHOOK_SECRET`** must match the Secret in the GitHub webhook settings. Configure a random secret in the backend process environment. An unset or empty value blocks verification.

The backend reads the process environment; it does not automatically load `.env`.
Export the secret before starting Uvicorn, or inject it at container runtime.
For the complete startup steps, a signed-request example, response codes, and
offline endpoint tests, see the [webhook receiver guide](../../backend/README.md#github-webhook-receiver-30).

#### Test signature verification locally

From the repository root with the backend environment active, run the following. The tests generate signatures with a fixed local test secret. They run independently of the endpoint.

```bash
cd backend
python -m pytest -q tests/unit/test_webhook_signature.py
```

The route should call `verify_webhook_signature(await request.body(), request.headers.get("X-Hub-Signature-256"))` before parsing JSON or dispatching the event. A valid signature returns normally. Catch `InvalidWebhookSignature` from `app.github.webhook_signature` to reject an unauthenticated request and `WebhookSecretNotConfigured` from `app.core.webhook` to report a configuration failure. Keep the secret, signature and request body out of logs.

### LLM provider

- **`LLM_API_KEY`**: key for the model provider. Sprint 1 agents are mocked, so you do not need one. Keep it out of logs, test fixtures and commits.

## Adding or renaming a variable

Variable names in `.env.example` are proposals, and the workstream that owns the code may change them. When you add, rename or remove one:

1. Update `.env.example` in the same pull request.
2. Update the table in this file.
3. Use an obviously fake placeholder value. Never a real secret.
4. If the code reads it, read it in one place (for example `backend/app/core/`) instead of scattering `os.environ` calls.

Questions about conventions go to the #5 owners (Saqib + Ronn).
