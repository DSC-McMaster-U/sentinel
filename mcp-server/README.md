# mcp-server/

The Sentinel MCP server, built with the Model Context Protocol Python SDK. It gives agents structured, read-only tools for inspecting repositories and security data.

| Path                         | What goes here                                                                          |
| ---------------------------- | --------------------------------------------------------------------------------------- |
| `src/sentinel_mcp/tools/`    | One module per MCP tool (e.g. `get_changed_files`, `get_dependency_changes`)            |
| `src/sentinel_mcp/adapters/` | Wrappers for external sources (GitHub API, package registries, vulnerability databases) |
| `tests/`                     | Tool and adapter tests                                                                  |

Tools should return **structured facts** (normalized JSON), not raw data for the model to interpret. Tools call adapters and never make raw HTTP calls themselves.

**Primary owners:** Toheeb + Parmeet (#3)

## Tools

### `get_workflow_files`

Returns the full contents of the GitHub Actions workflow files in a repository.

| Input        | Required | Description                                          |
| ------------ | -------- | ---------------------------------------------------- |
| `repository` | Yes      | `owner/repo`                                         |
| `ref`        | No       | Branch, tag or commit SHA. Defaults to default branch. When reviewing a pull request, pass the PR's head commit SHA so results reflect the PR's code. |

| Output              | Description                                                |
| ------------------- | ---------------------------------------------------------- |
| `files[].path`      | Path of the workflow file                                  |
| `files[].size`      | Size in bytes                                              |
| `files[].content`   | File text, or `null` if the file is too large or couldn't be read |
| `files[].too_large` | `true` if the file is over 100,000 bytes (not downloaded)  |
| `files[].error`     | Set instead of `content` if this entry couldn't be read as a file (e.g. a submodule placed under `.github/workflows/` with a workflow-like name); other files in the result are unaffected |
| `truncated`         | `true` if there were more than 20 workflow files           |

- Only `.yml` and `.yaml` files directly inside `.github/workflows/` are read.
- A repository with no workflows returns an empty `files` list.
- A missing or inaccessible repository or ref, rate limits and other API failures return a tool error. A failure reading one individual entry (not the whole repository/ref) is reported per-file via `error` instead.
- Paths are validated: a leading `/` or a `.`/`..` path segment is rejected.
- **Permissions:** read-only. A fine-grained `GITHUB_TOKEN` needs only **Contents: Read**; public repositories work without a token.

### `get_dependency_files`

Returns the full contents of supported dependency manifests and lockfiles in a repository.

| Input        | Required | Description                                                                                                              |
| ------------ | -------- | ------------------------------------------------------------------------------------------------------------------------ |
| `repository` | Yes      | `owner/repo`                                                                                                             |
| `ref`        | No       | Branch, tag or commit SHA. Defaults to default branch. Prefer passing a commit SHA so tree and file contents stay in sync |

| Output              | Description                                                                                                                         |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `files[].path`      | Repository-relative path of the dependency file                                                                                     |
| `files[].size`      | Size in bytes                                                                                                                       |
| `files[].content`   | File text, or `null` if the file is too large                                                                                       |
| `files[].too_large` | `true` if the file is over 500,000 bytes (not downloaded)                                                                           |
| `truncated`         | `true` if more than 20 matching files exist, the 2,000,000-byte total download budget is reached, or GitHub's tree was truncated    |

- Matches `package.json`, `package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock`, and `pnpm-lock.yaml` across root and nested directories, excluding symlinks and paths inside `node_modules`.
- Prefer passing a commit SHA rather than a branch name for `ref` so the tree listing and downloaded file contents come from the same commit.
- An empty repository or a repository with no matching dependency files returns an empty `files` list.
- A missing or inaccessible repository or ref, rate limits and other API failures return a tool error.
- **Permissions:** read-only. A fine-grained `GITHUB_TOKEN` needs only **Contents: Read**; public repositories work without a token.

## Local Setup

From the repository root, create and activate a virtual environment if not created already, then install `mcp-server` in editable mode:

```bash
uv venv
source .venv/bin/activate
uv pip install -e "./mcp-server[dev]"
```

_(Issue #5 tracks the shared repository-wide dependency setup.)_

## Running Lint and Tests

From `mcp-server/` with your virtual environment active (after installing with `[dev]` extras):

```bash
cd mcp-server
ruff check .
python -m pytest -v
```

These are the same checks GitHub Actions runs in CI on pull requests. All tests mock external HTTP calls with `httpx2.MockTransport` and fake adapters, so they run completely offline without a live server or `GITHUB_TOKEN`.

## Running the MCP Server Manually

From `mcp-server/` with your virtual environment active, launch the interactive MCP Inspector:

```bash
# Recommended (with uv):
uv run mcp dev src/sentinel_mcp/server.py

# Or without uv (using npx from npm ecosystem):
npx @modelcontextprotocol/inspector python src/sentinel_mcp/server.py
```

This starts the server and opens the MCP Inspector in your browser:

1. Toggle the server connection on under **Servers**.
2. Open the **Tools** tab to inspect schemas and run tools such as `get_changed_files`.

> **Note:** Public GitHub repositories work without authentication (subject to GitHub's unauthenticated rate limit). Set `GITHUB_TOKEN` in your environment for higher rate limits or private repositories.
