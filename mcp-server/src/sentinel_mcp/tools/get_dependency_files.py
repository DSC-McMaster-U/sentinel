from pathlib import PurePosixPath

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ValidationError

from sentinel_mcp.adapters import (
    GitHubAdapter,
    GitHubAdapterError,
    GitHubUpstreamError,
)
from sentinel_mcp.app import AppContext, mcp

# from the backend. #TODO: figure out a better way to share code
_DEPENDENCY_FILES = {"package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml"}

MAX_FILES = 20
MAX_FILE_BYTES = 500_000


class DependencyFile(BaseModel):
    path: str
    size: int
    content: str | None = None
    too_large: bool = False


class DependencyFilesResult(BaseModel):
    files: list[DependencyFile]
    truncated: bool = False


class _TreeEntry(BaseModel, strict=True):
    path: str
    type: str
    mode: str = ""
    size: int | None = None


def _is_dependency_entry(entry: _TreeEntry) -> bool:
    if entry.type != "blob" or entry.mode == "120000":
        return False
    posix_path = PurePosixPath(entry.path)
    return (
        posix_path.name in _DEPENDENCY_FILES
        and "node_modules" not in posix_path.parts
    )


async def _find_dependency_files(
    gh: GitHubAdapter,
    repository: str,
    ref: str | None,
) -> tuple[list[_TreeEntry], bool]:
    try:
        res = await gh.get_repo_tree(repository, ref=ref)
    except GitHubUpstreamError as ex:
        # GitHub returns 409 Conflict for an empty repository on /git/trees.
        if ex.status_code == 409:
            return ([], False)
        raise

    entries = [_TreeEntry.model_validate(item) for item in res["tree"]]
    matches = [entry for entry in entries if _is_dependency_entry(entry)]
    return (matches, res["truncated"])


@mcp.tool()
async def get_dependency_files(
    repository: str, ctx: Context[AppContext], ref: str | None = None
) -> DependencyFilesResult:
    """Return dependency manifest and lockfile contents for a repository ('owner/repo' format).

    ref is a branch, tag or commit SHA; the default branch is used if omitted.
    At most 20 matching files are returned and 'truncated' is true if more exist or the tree was truncated.
    Files over 500000 bytes have 'too_large' set and no content.
    """

    gh = ctx.request_context.lifespan_context.github

    try:
        matches, tree_truncated = await _find_dependency_files(gh, repository, ref)

        files: list[DependencyFile] = []
        for entry in matches[:MAX_FILES]:
            if entry.size is None or entry.size < 0:
                raise ToolError("GitHub API response mismatch.")
            if entry.size > MAX_FILE_BYTES:
                files.append(
                    DependencyFile(path=entry.path, size=entry.size, too_large=True)
                )
                continue
            content = await gh.get_file_content(repository, entry.path, ref)
            files.append(
                DependencyFile(path=entry.path, size=entry.size, content=content)
            )
    except GitHubAdapterError as ex:
        raise ToolError(ex.message) from ex
    except ValidationError as ex:
        raise ToolError("GitHub API response mismatch.") from ex

    return DependencyFilesResult(
        files=files,
        truncated=tree_truncated or len(matches) > MAX_FILES,
    )
