from typing import Any, cast

import pytest
from mcp.server.context import ServerRequestContext
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.session import ServerSession

from sentinel_mcp.adapters import (
    GitHubAdapter,
    GitHubAuthError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
)
from sentinel_mcp.app import AppContext, mcp
from sentinel_mcp.tools import get_workflow_files
from sentinel_mcp.tools.get_workflow_files import MAX_FILE_BYTES, MAX_FILES


@pytest.fixture
def anyio_backend():
    return "asyncio"


def entry(name: str, *, size: int = 10, type: str = "file") -> dict[str, Any]:
    return {"name": name, "type": type, "size": size}


class FakeGitHubAdapter:
    def __init__(
        self,
        listings: dict[str, Any],
        file_error: Exception | None = None,
        file_errors: dict[str, Exception] | None = None,
    ):
        self.listings = listings
        self.file_error = file_error
        self.file_errors = file_errors or {}
        self.listed: list[tuple[str, str | None]] = []
        self.fetched: list[tuple[str, str | None]] = []

    async def list_directory(self, repo: str, path: str, ref: str | None = None):
        self.listed.append((path, ref))
        result = self.listings[path]
        if isinstance(result, Exception):
            raise result
        return result

    async def get_file_content(self, repo: str, path: str, ref: str | None = None):
        self.fetched.append((path, ref))
        if path in self.file_errors:
            raise self.file_errors[path]
        if self.file_error is not None:
            raise self.file_error
        return f"content of {path}"


def make_ctx(adapter: Any) -> Context[AppContext, Any]:
    req_ctx = ServerRequestContext(
        session=cast(ServerSession, None),
        lifespan_context=AppContext(github=cast(GitHubAdapter, adapter)),
        protocol_version="2025-11-25",
        method="tools/call",
    )
    return Context(request_context=req_ctx)


def workflows(*entries: dict[str, Any]) -> FakeGitHubAdapter:
    return FakeGitHubAdapter({".github/workflows": list(entries)})


@pytest.mark.anyio
async def test_mcp_registers_get_workflow_files():
    tools = await mcp.list_tools()
    assert any(tool.name == "get_workflow_files" for tool in tools)


@pytest.mark.anyio
async def test_returns_only_yaml_files():
    gh = workflows(
        entry("ci.yml"),
        entry("release.yaml"),
        entry("notes.md"),
        entry("folder.yml", type="dir"),
        entry("link.yml", type="symlink"),
    )

    result = await get_workflow_files("o/r", make_ctx(gh))

    assert [f.path for f in result.files] == [
        ".github/workflows/ci.yml",
        ".github/workflows/release.yaml",
    ]
    assert result.files[0].content == "content of .github/workflows/ci.yml"
    assert result.files[0].too_large is False
    assert result.truncated is False


@pytest.mark.anyio
async def test_reads_listing_and_files_at_the_same_ref():
    gh = workflows(entry("ci.yml"))

    await get_workflow_files("o/r", make_ctx(gh), ref="abc123")

    assert gh.listed == [(".github/workflows", "abc123")]
    assert gh.fetched == [(".github/workflows/ci.yml", "abc123")]


@pytest.mark.anyio
async def test_oversized_file_is_reported_and_not_downloaded():
    gh = workflows(
        entry("big.yml", size=MAX_FILE_BYTES + 1),
        entry("edge.yml", size=MAX_FILE_BYTES),
    )

    result = await get_workflow_files("o/r", make_ctx(gh))

    big, edge = result.files
    assert big.too_large is True
    assert big.content is None
    assert big.size == MAX_FILE_BYTES + 1
    assert edge.too_large is False
    assert gh.fetched == [(".github/workflows/edge.yml", None)]


@pytest.mark.anyio
async def test_file_count_is_capped_and_reported():
    gh = workflows(*[entry(f"w{i:03}.yml") for i in range(MAX_FILES + 3)])

    result = await get_workflow_files("o/r", make_ctx(gh))

    assert len(result.files) == MAX_FILES
    assert len(gh.fetched) == MAX_FILES
    assert result.truncated is True


@pytest.mark.anyio
async def test_repo_without_workflows_returns_empty_list():
    gh = FakeGitHubAdapter(
        {".github/workflows": GitHubNotFoundError("missing"), "": []}
    )

    result = await get_workflow_files("o/r", make_ctx(gh), ref="main")

    assert result.files == []
    assert result.truncated is False
    assert gh.listed == [(".github/workflows", "main"), ("", "main")]


@pytest.mark.anyio
async def test_inaccessible_repo_or_ref_raises_tool_error():
    gh = FakeGitHubAdapter(
        {
            ".github/workflows": GitHubNotFoundError("missing"),
            "": GitHubNotFoundError("missing"),
        }
    )

    with pytest.raises(ToolError, match="Repository or ref"):
        await get_workflow_files("o/r", make_ctx(gh))


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [
        GitHubAuthError("GitHub API rejected credentials (401)."),
        GitHubRateLimitError("GitHub API rate limit exceeded."),
        GitHubUpstreamError("GitHub API returned HTTP 500."),
    ],
)
async def test_listing_errors_become_tool_errors(error):
    gh = FakeGitHubAdapter({".github/workflows": error})

    with pytest.raises(ToolError) as exc_info:
        await get_workflow_files("o/r", make_ctx(gh))

    assert str(exc_info.value) == error.message


@pytest.mark.anyio
async def test_file_download_error_is_reported_per_file_not_raised():
    gh = FakeGitHubAdapter(
        {".github/workflows": [entry("ci.yml"), entry("release.yaml")]},
        file_error=GitHubUpstreamError("Unexpected file content response from GitHub."),
    )

    result = await get_workflow_files("o/r", make_ctx(gh))

    assert len(result.files) == 2
    for file in result.files:
        assert file.content is None
        assert file.error == "Unexpected file content response from GitHub."


@pytest.mark.anyio
async def test_submodule_masquerading_as_file_does_not_block_other_workflows():
    # GitHub lists some submodules as type "file" with size 0; fetching their
    # content fails even though the directory listing looked fine.
    gh = FakeGitHubAdapter(
        {".github/workflows": [entry("ci.yml", size=0), entry("release.yaml")]},
        file_errors={
            ".github/workflows/ci.yml": GitHubUpstreamError(
                "Unexpected file content response from GitHub."
            )
        },
    )

    result = await get_workflow_files("o/r", make_ctx(gh))

    assert len(result.files) == 2
    broken, ok = result.files
    assert broken.path == ".github/workflows/ci.yml"
    assert broken.content is None
    assert broken.error is not None
    assert ok.path == ".github/workflows/release.yaml"
    assert ok.content == "content of .github/workflows/release.yaml"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_entry",
    [
        {"type": "file", "size": 1},
        {"type": "file", "name": "a.yml"},
        {"type": "file", "name": "a.yml", "size": "big"},
        {"type": "file", "name": None, "size": 1},
    ],
)
async def test_malformed_entry_raises_tool_error(bad_entry):
    with pytest.raises(ToolError, match="GitHub API response mismatch"):
        await get_workflow_files("o/r", make_ctx(workflows(bad_entry)))
