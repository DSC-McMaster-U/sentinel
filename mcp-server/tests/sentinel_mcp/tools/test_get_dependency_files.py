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
from sentinel_mcp.tools import get_dependency_files
from sentinel_mcp.tools.get_dependency_files import (
    MAX_FILE_BYTES,
    MAX_FILES,
    MAX_TOTAL_BYTES,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def tree_entry(
    path: str,
    *,
    size: int | None = 10,
    type: str = "blob",
    mode: str = "100644",
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "path": path,
        "type": type,
        "mode": mode,
        "sha": "deadbeef",
        "url": "https://api.github.com/repos/o/r/git/blobs/deadbeef",
    }
    if size is not None:
        item["size"] = size
    return item


class FakeGitHubAdapter:
    def __init__(
        self,
        tree_entries: list[dict[str, Any]] | None = None,
        *,
        truncated: bool = False,
        tree_error: Exception | None = None,
        file_error: Exception | None = None,
    ):
        self.tree_entries = tree_entries or []
        self.truncated = truncated
        self.tree_error = tree_error
        self.file_error = file_error
        self.tree_calls: list[tuple[str, bool, str | None]] = []
        self.fetched: list[tuple[str, str, str | None]] = []

    async def get_repo_tree(
        self, repo: str, recursive: bool = True, ref: str | None = None
    ) -> dict[str, Any]:
        self.tree_calls.append((repo, recursive, ref))
        if self.tree_error is not None:
            raise self.tree_error
        return {"tree": self.tree_entries, "truncated": self.truncated}

    async def get_file_content(
        self, repo: str, path: str, ref: str | None = None
    ) -> str:
        self.fetched.append((repo, path, ref))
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


def repo_tree(*entries: dict[str, Any], truncated: bool = False) -> FakeGitHubAdapter:
    return FakeGitHubAdapter(list(entries), truncated=truncated)


@pytest.mark.anyio
async def test_mcp_registers_get_dependency_files():
    tools = await mcp.list_tools()
    assert any(tool.name == "get_dependency_files" for tool in tools)


@pytest.mark.anyio
async def test_returns_only_allowlisted_dependency_files_including_nested():
    gh = repo_tree(
        tree_entry("package.json"),
        tree_entry("frontend/package-lock.json"),
        tree_entry("api/npm-shrinkwrap.json"),
        tree_entry("services/web/yarn.lock"),
        tree_entry("packages/app/pnpm-lock.yaml"),
        tree_entry("README.md"),
        tree_entry("lock"),
        tree_entry("json"),
        tree_entry("package.json.bak"),
        tree_entry("frontend/package.json", type="tree", mode="040000", size=None),
        tree_entry("links/package.json", mode="120000"),
        tree_entry("node_modules/pkg/package.json"),
        tree_entry("frontend/node_modules/pkg/package.json"),
    )

    result = await get_dependency_files("o/r", make_ctx(gh))

    assert [f.path for f in result.files] == [
        "package.json",
        "frontend/package-lock.json",
        "api/npm-shrinkwrap.json",
        "services/web/yarn.lock",
        "packages/app/pnpm-lock.yaml",
    ]
    assert result.files[0].content == "content of package.json"
    assert result.files[0].too_large is False
    assert result.truncated is False


@pytest.mark.anyio
async def test_get_dependency_files_via_mcp_call_tool():
    gh = repo_tree(tree_entry("package.json", size=24))

    res = await mcp.call_tool(
        "get_dependency_files",
        {"repository": "DSC-McMaster-U/sentinel", "ref": "main"},
        context=make_ctx(gh),
    )

    assert isinstance(res, CallToolResult)
    assert res.is_error is False
    assert res.structured_content == {
        "files": [
            {
                "path": "package.json",
                "size": 24,
                "content": "content of package.json",
                "too_large": False,
            }
        ],
        "truncated": False,
    }


@pytest.mark.anyio
async def test_reads_tree_and_files_at_the_same_ref():
    gh = repo_tree(tree_entry("package.json"))

    await get_dependency_files("o/r", make_ctx(gh), ref="abc123")

    assert gh.tree_calls == [("o/r", True, "abc123")]
    assert gh.fetched == [("o/r", "package.json", "abc123")]


@pytest.mark.anyio
async def test_oversized_file_is_reported_and_not_downloaded():
    gh = repo_tree(
        tree_entry("package-lock.json", size=MAX_FILE_BYTES + 1),
        tree_entry("package.json", size=MAX_FILE_BYTES),
    )

    result = await get_dependency_files("o/r", make_ctx(gh))

    big, edge = result.files
    assert big.too_large is True
    assert big.content is None
    assert big.size == MAX_FILE_BYTES + 1
    assert edge.too_large is False
    assert edge.content == "content of package.json"
    assert gh.fetched == [("o/r", "package.json", None)]


@pytest.mark.anyio
async def test_exact_max_files_is_not_marked_truncated():
    gh = repo_tree(*[tree_entry(f"pkg{i:03}/package.json") for i in range(MAX_FILES)])

    result = await get_dependency_files("o/r", make_ctx(gh))

    assert len(result.files) == MAX_FILES
    assert len(gh.fetched) == MAX_FILES
    assert result.truncated is False


@pytest.mark.anyio
async def test_file_count_is_capped_and_reported():
    gh = repo_tree(*[tree_entry(f"pkg{i:03}/package.json") for i in range(MAX_FILES + 3)])

    result = await get_dependency_files("o/r", make_ctx(gh))

    assert len(result.files) == MAX_FILES
    assert len(gh.fetched) == MAX_FILES
    assert result.truncated is True


@pytest.mark.anyio
async def test_exact_total_byte_budget_is_not_marked_truncated():
    count = MAX_TOTAL_BYTES // MAX_FILE_BYTES
    remainder = MAX_TOTAL_BYTES % MAX_FILE_BYTES
    entries = [
        tree_entry(f"pkg{i}/package-lock.json", size=MAX_FILE_BYTES)
        for i in range(count)
    ]
    if remainder:
        entries.append(tree_entry("extra/package.json", size=remainder))
    gh = repo_tree(*entries)

    result = await get_dependency_files("o/r", make_ctx(gh))

    assert len(result.files) == len(entries)
    assert len(gh.fetched) == len(entries)
    assert result.truncated is False


@pytest.mark.anyio
async def test_total_byte_budget_stops_downloads_and_marks_truncated():
    count = MAX_TOTAL_BYTES // MAX_FILE_BYTES
    entries = [
        tree_entry(f"pkg{i}/package-lock.json", size=MAX_FILE_BYTES)
        for i in range(count)
    ]
    entries.append(tree_entry("overflow/package.json", size=1))
    entries.append(tree_entry("later/package.json", size=1))
    gh = repo_tree(*entries)

    result = await get_dependency_files("o/r", make_ctx(gh))

    assert [f.path for f in result.files] == [
        f"pkg{i}/package-lock.json" for i in range(count)
    ]
    assert len(gh.fetched) == count
    assert result.truncated is True


@pytest.mark.anyio
async def test_oversized_file_does_not_consume_total_byte_budget():
    gh = repo_tree(
        tree_entry("huge/package-lock.json", size=MAX_TOTAL_BYTES + 1),
        tree_entry("pkg/package.json", size=MAX_FILE_BYTES),
    )

    result = await get_dependency_files("o/r", make_ctx(gh))

    huge, small = result.files
    assert huge.too_large is True
    assert huge.content is None
    assert small.too_large is False
    assert small.content == "content of pkg/package.json"
    assert gh.fetched == [("o/r", "pkg/package.json", None)]
    assert result.truncated is False


@pytest.mark.anyio
async def test_github_tree_truncation_is_reported_even_below_max_files():
    gh = repo_tree(tree_entry("package.json"), truncated=True)

    result = await get_dependency_files("o/r", make_ctx(gh))

    assert len(result.files) == 1
    assert result.truncated is True


@pytest.mark.anyio
async def test_repo_without_dependency_files_returns_empty_list():
    gh = repo_tree(
        tree_entry("README.md"),
        tree_entry("src", type="tree", mode="040000", size=None),
    )

    result = await get_dependency_files("o/r", make_ctx(gh), ref="main")

    assert result.files == []
    assert result.truncated is False
    assert gh.fetched == []


@pytest.mark.anyio
async def test_empty_repository_409_returns_empty_list():
    gh = FakeGitHubAdapter(
        tree_error=GitHubUpstreamError("GitHub API returned HTTP 409.", status_code=409)
    )

    result = await get_dependency_files("o/r", make_ctx(gh))

    assert result.files == []
    assert result.truncated is False


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [
        GitHubNotFoundError("Repository 'o/r' or ref 'HEAD' was not found.", status_code=404),
        GitHubInvalidInputError("repository must be in 'owner/repo' format"),
        GitHubAuthError("GitHub API rejected credentials (401).", status_code=401),
        GitHubRateLimitError("GitHub API rate limit exceeded.", status_code=429),
        GitHubUpstreamError("GitHub API returned HTTP 500.", status_code=500),
    ],
)
async def test_tree_errors_become_tool_errors(error):
    gh = FakeGitHubAdapter(tree_error=error)

    with pytest.raises(ToolError) as exc_info:
        await get_dependency_files("o/r", make_ctx(gh))

    assert str(exc_info.value) == error.message


@pytest.mark.anyio
async def test_file_download_error_becomes_tool_error():
    gh = FakeGitHubAdapter(
        [tree_entry("package.json")],
        file_error=GitHubRateLimitError("GitHub API rate limit exceeded."),
    )

    with pytest.raises(ToolError, match="rate limit"):
        await get_dependency_files("o/r", make_ctx(gh))


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_entry",
    [
        {"type": "blob", "size": 1},
        {"path": "package.json", "size": 1},
        {"path": "package.json", "type": "blob", "size": "big"},
        {"path": "package.json", "type": "blob"},
        {"path": "package.json", "type": "blob", "size": -1},
    ],
)
async def test_malformed_tree_entry_raises_tool_error(bad_entry):
    with pytest.raises(ToolError, match="GitHub API response mismatch"):
        await get_dependency_files("o/r", make_ctx(repo_tree(bad_entry)))
