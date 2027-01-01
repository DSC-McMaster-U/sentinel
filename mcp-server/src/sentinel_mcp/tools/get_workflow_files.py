from typing import Any

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ValidationError

from sentinel_mcp.adapters import (
    GitHubAdapter,
    GitHubAdapterError,
    GitHubNotFoundError,
)
from sentinel_mcp.app import AppContext, mcp

WORKFLOW_DIR = ".github/workflows"
MAX_FILES = 20
MAX_FILE_BYTES = 100_000


class WorkflowFile(BaseModel):
    path: str
    size: int
    content: str | None = None
    too_large: bool = False
    error: str | None = None


class WorkflowFilesResult(BaseModel):
    files: list[WorkflowFile]
    truncated: bool = False


class _DirectoryEntry(BaseModel, strict=True):
    name: str
    type: str
    size: int


async def _list_workflow_entries(
    gh: GitHubAdapter, repository: str, ref: str | None
) -> list[dict[str, Any]]:
    try:
        return await gh.list_directory(repository, WORKFLOW_DIR, ref)
    except GitHubNotFoundError:
        pass

    # A 404 can mean "no workflows" or "no such repo/ref". Listing the root
    # at the same ref tells them apart.
    try:
        await gh.list_directory(repository, "", ref)
    except GitHubNotFoundError as ex:
        raise ToolError("Repository or ref was not found or is inaccessible.") from ex
    return []


@mcp.tool()
async def get_workflow_files(
    repository: str, ctx: Context[AppContext], ref: str | None = None
) -> WorkflowFilesResult:
    """Return GitHub Actions workflow files of a repository ('owner/repo' format).

    ref is a branch, tag or commit SHA; agents reviewing a pull request
    should pass the PR head commit SHA so results reflect the PR's code.
    The default branch is used if ref is omitted.
    At most 20 files are returned and 'truncated' is true if there are more.
    Files over 100000 bytes have 'too_large' set and no content. An entry
    that cannot be read as a file (for example, a submodule placed under
    .github/workflows with a workflow-like name) is returned with 'error'
    set instead of failing the whole call.
    """

    gh = ctx.request_context.lifespan_context.github

    try:
        raw_entries = await _list_workflow_entries(gh, repository, ref)
        entries = [_DirectoryEntry.model_validate(item) for item in raw_entries]
        matches = [
            e for e in entries if e.type == "file" and e.name.endswith((".yml", ".yaml"))
        ]

        files: list[WorkflowFile] = []
        for entry in matches[:MAX_FILES]:
            path = f"{WORKFLOW_DIR}/{entry.name}"
            if entry.size > MAX_FILE_BYTES:
                files.append(WorkflowFile(path=path, size=entry.size, too_large=True))
                continue
            try:
                content = await gh.get_file_content(repository, path, ref)
            except GitHubAdapterError as ex:
                files.append(WorkflowFile(path=path, size=entry.size, error=ex.message))
                continue
            files.append(WorkflowFile(path=path, size=entry.size, content=content))
    except GitHubAdapterError as ex:
        raise ToolError(ex.message) from ex
    except ValidationError as ex:
        raise ToolError("GitHub API response mismatch.") from ex

    return WorkflowFilesResult(files=files, truncated=len(matches) > MAX_FILES)
