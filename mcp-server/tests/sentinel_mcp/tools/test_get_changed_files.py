from typing import Any, cast

import pytest
from mcp.server.context import ServerRequestContext
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.session import ServerSession
from mcp_types import CallToolResult

from sentinel_mcp.adapters import (
    GitHubAdapter,
    GitHubAuthError,
    GitHubInvalidInputError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
)
from sentinel_mcp.app import AppContext, mcp
from sentinel_mcp.schema import FileChangeStatus
from sentinel_mcp.tools import get_changed_files
from sentinel_mcp.tools.get_changed_files import ChangedFileResult


@pytest.fixture
def anyio_backend():
    return "asyncio"


class FakeGitHubAdapter:
    def __init__(self, response=None, error: Exception | None = None):
        self.response = response or []
        self.error = error
        self.calls: list[tuple[str, int]] = []

    async def get_pr_files(self, repo: str, pull_number: int):
        self.calls.append((repo, pull_number))
        if self.error is not None:
            raise self.error
        return self.response


def make_ctx(adapter: Any) -> Context[AppContext, Any]:
    req_ctx = ServerRequestContext(
        session=cast(ServerSession, None),
        lifespan_context=AppContext(github=cast(GitHubAdapter, adapter)),
        protocol_version="2025-11-25",
        method="tools/call",
    )
    return Context(request_context=req_ctx)


@pytest.mark.anyio
async def test_mcp_registers_get_changed_files():
    tools = await mcp.list_tools()
    assert any(tool.name == "get_changed_files" for tool in tools)
    pytest.fail("Intentional failure to verify the MCP CI pytest step")


@pytest.mark.anyio
async def test_get_changed_files_normalizes_files():
    fake_payload = [
        {
            "sha": "ignored",
            "filename": "abc/new.py",
            "previous_filename": "abc/old.py",
            "status": "renamed",
            "additions": 2,
            "deletions": 1,
        }
    ]

    fake_adapter = FakeGitHubAdapter(response=fake_payload)

    # act
    result = await get_changed_files("owner/repo", 2, make_ctx(fake_adapter))

    # assert
    assert isinstance(result, ChangedFileResult)
    assert fake_adapter.calls == [("owner/repo", 2)]
    assert len(result.files) == 1
    file = result.files[0]
    assert file.path == "abc/new.py"
    assert file.previous_path == "abc/old.py"
    assert file.status is FileChangeStatus.renamed
    assert file.patch is None


@pytest.mark.anyio
async def test_get_changed_files_via_mcp_call_tool():
    # arrange
    fake_adapter = FakeGitHubAdapter(
        response=[
            {
                "filename": "package.json",
                "status": "modified",
                "additions": 1,
                "deletions": 1,
                "patch": "@@ -1 +1 @@\n-old\n+new",
            }
        ]
    )

    # act
    res = await mcp.call_tool(
        "get_changed_files",
        {"repository": "DSC-McMaster-U/sentinel", "pull_number": 7},
        context=make_ctx(fake_adapter),
    )

    # assert
    assert isinstance(
        res, CallToolResult
    )  # mcp package allows has a tool result in a union which messes up types
    assert res.is_error is False
    assert res.structured_content == {
        "files": [
            {
                "path": "package.json",
                "status": "modified",
                "additions": 1,
                "deletions": 1,
                "patch": "@@ -1 +1 @@\n-old\n+new",
                "previous_path": None,
            }
        ]
    }


@pytest.mark.anyio
@pytest.mark.parametrize("status", ["copied", "changed", "unchanged"])
async def test_get_changed_files_handles_extended_github_statuses(status):
    fake_adapter = FakeGitHubAdapter(
        response=[
            {
                "filename": f"scripts/{status}.sh",
                "status": status,
                "additions": 0,
                "deletions": 0,
                "patch": None,
            }
        ]
    )

    result = await get_changed_files("owner/repo", 1, make_ctx(fake_adapter))

    assert len(result.files) == 1
    file = result.files[0]
    assert file.path == f"scripts/{status}.sh"
    assert file.status is FileChangeStatus(status)
    assert file.additions == 0
    assert file.deletions == 0
    assert file.patch is None
    assert file.previous_path is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_item",
    [
        {"status": "modified", "additions": 1, "deletions": 0},  # missing filename
        {
            "filename": "a.py",
            "status": "unknown",
            "additions": 1,
            "deletions": 0,
        },  # invalid status
        {
            "filename": "new.py",
            "status": "renamed",
            "additions": 0,
            "deletions": 0,
        },  # renamed without previous_filename
        {
            "filename": "a.py",
            "status": "modified",
            "additions": -1,
            "deletions": 0,
        },  # negative additions
    ],
)
async def test_get_changed_files_raises_tool_error_on_malformed_file_entry(bad_item):
    fake_adapter = FakeGitHubAdapter(response=[bad_item])

    with pytest.raises(ToolError, match="GitHub API response mismatch"):
        await get_changed_files("owner/repo", 1, make_ctx(fake_adapter))


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "expected_msg"),
    [
        (GitHubNotFoundError("Pull request #1 in 'o/r' was not found.", status_code=404), "not found"),
        (GitHubAuthError("GitHub API rejected credentials (401).", status_code=401), "rejected credentials"),
        (GitHubRateLimitError("GitHub API rate limit exceeded.", status_code=403), "rate limit"),
        (GitHubUpstreamError("GitHub API returned HTTP 500.", status_code=500), "HTTP 500"),
        (GitHubInvalidInputError("repository must be in 'owner/repo' format"), "owner/repo"),
    ],
)
async def test_get_changed_files_maps_adapter_errors_to_tool_error(
    error, expected_msg
):
    with pytest.raises(ToolError, match=expected_msg):
        await get_changed_files("o/r", 1, ctx=make_ctx(FakeGitHubAdapter(error=error)))
