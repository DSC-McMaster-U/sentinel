# Getting Started

This guide gets you from zero to your first pull request. For the full rules (commit format, review expectations, linking issues), see [CONTRIBUTING.md](../../CONTRIBUTING.md).

## 1. Prerequisites

- [Git](https://git-scm.com/downloads) and a GitHub account with access to the repository
- Python 3.12 for running the backend checks directly
- Python 3.11 or newer for MCP development
- Node.js LTS for frontend work, once the frontend app is initialized
- Docker if you want to run the backend tests in a container

## 2. Clone the Repository

```bash
git clone https://github.com/DSC-McMaster-U/sentinel.git
cd sentinel
```

The backend lint and unit tests can run without a `.env` file. If you are
setting up an integration that needs one, copy `.env.example` to `.env`. See [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md) for what each variable does.
**Never commit `.env`.**

```bash
cp .env.example .env              # macOS / Linux
Copy-Item .env.example .env       # Windows PowerShell
```

### Install and run the backend checks

From the repository root, create and activate a virtual environment. This
keeps Sentinel's Python packages separate from your other projects.

On macOS, Linux or WSL:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

With the environment active, run these commands from the repository root:

```sh
python -m pip install -r backend/requirements.txt
python -m pip install -e ./mcp-server
cd backend
ruff check .
python -m pytest
```

Ruff checks the Python source for lint issues. pytest runs the automated
tests. See the [backend README](../../backend/README.md) to start the API
directly, or the [Docker instructions](../../infrastructure/docker/README.md)
to start the API or run its tests in a container.

## 3. Find Your Directory

Find your group in [REPOSITORY_STRUCTURE.md](../architecture/REPOSITORY_STRUCTURE.md), then read the `README.md` in your directory. It explains what belongs there and lists your Sprint 1 TODOs.

| Group | Start here |
| --- | --- |
| Neel + Alex (#1) | `backend/app/workflows/`, `backend/app/agents/` |
| Jin + Behzad (#2) | `docs/security-checks/`, `evaluation/fixtures/` |
| Toheeb + Parmeet (#3) | `backend/app/api/`, `mcp-server/` |
| Yug + Nana (#4) | `backend/app/retrieval/` |
| Saqib + Ronn (#5) | `infrastructure/`, `.github/workflows/`, `.env.example` |
| Sarthak + Rohit (#6) | `frontend/`, `evaluation/` |
| Ronn + Neel (#7) | `backend/app/schemas/` |
| Parmeet (#9) | `backend/app/services/`, `backend/tests/integration/` |

## 4. Create a Feature Branch

Pick or claim your GitHub issue first, then branch from an up-to-date `main`:

```bash
git checkout main
git pull origin main
git checkout -b feat/12-mock-review-endpoint
```

Branch format: `<type>/<issue-number>-short-description`, where type is one of `feat`, `fix`, `docs`, `chore`, `refactor`, `test` or `ci`.

## 5. Commit and Push

```bash
git add <files>
git commit -m "feat: add mock review endpoint (#12)"
git push -u origin feat/12-mock-review-endpoint
```

Commit often and keep each commit focused. Don't commit secrets, `.env` files or generated folders (`node_modules/`, `.venv/`).

## 6. Open a Pull Request

1. On GitHub, open a pull request from your branch into `main`. Open it as a **Draft** if it's still a work in progress.
2. Fill in the PR template and include `Closes #<issue-number>`.
3. Self-review the diff, make sure tests pass, then mark it **Ready for review**.
4. Address every review comment. Once it's approved and CI passes, the PR is squash- or rebase-merged and the branch is deleted automatically.

`main` is protected, so all changes go through pull requests.

## Getting Help

Ask in the team Discord, or comment on your issue. If you're stuck for more than a day, say so early. That's what the team is for.
