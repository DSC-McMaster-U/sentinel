import asyncio

import httpx2
from sentinel_mcp.adapters import GitHubAdapter

from app.schemas.pull_request import PullRequestInput
from app.services.pull_request_intake import fetch_pull_request


def test_fetch_pull_request_with_real_adapter():
    requested_paths = []

    def handle_request(request):
        path = request.url.path
        requested_paths.append(path)

        if path == "/repos/owner/repo":
            return httpx2.Response(
                200,
                json={
                    "owner": {"login": "owner"},
                    "name": "repo",
                    "full_name": "owner/repo",
                    "html_url": "https://github.com/owner/repo",
                    "default_branch": "main",
                },
            )

        if path == "/repos/owner/repo/pulls/42":
            return httpx2.Response(
                200,
                json={
                    "number": 42,
                    "title": "Update dependencies",
                    "body": None,
                    "user": {"login": "contributor"},
                    "base": {"ref": "main", "sha": "base123"},
                    "head": {"ref": "update", "sha": "head456"},
                    "html_url": "https://github.com/owner/repo/pull/42",
                    "created_at": "2026-11-10T12:00:00Z",
                    "updated_at": "2026-11-11T12:00:00Z",
                    "changed_files": 1,
                },
            )

        if path == "/repos/owner/repo/pulls/42/files":
            return httpx2.Response(
                200,
                json=[
                    {
                        "filename": "package.json",
                        "status": "modified",
                        "additions": 2,
                        "deletions": 1,
                        "patch": "@@ sample diff @@",
                    }
                ],
            )

        raise AssertionError(f"Unexpected request: {request.url}")

    async def run_intake():
        transport = httpx2.MockTransport(handle_request)

        async with GitHubAdapter(
            token="test-token",
            transport=transport,
        ) as adapter:
            return await fetch_pull_request(adapter, "owner/repo", 42)

    result = asyncio.run(run_intake())

    assert isinstance(result, PullRequestInput)
    assert result.repository.full_name == "owner/repo"
    assert result.pr_number == 42
    assert result.head_sha == "head456"
    assert len(result.files_changed) == 1
    assert result.files_changed[0].path == "package.json"
    assert result.files_changed[0].patch == "@@ sample diff @@"

    assert sorted(requested_paths) == sorted([
        "/repos/owner/repo",
        "/repos/owner/repo/pulls/42",
        "/repos/owner/repo/pulls/42",
        "/repos/owner/repo/pulls/42/files",
    ])