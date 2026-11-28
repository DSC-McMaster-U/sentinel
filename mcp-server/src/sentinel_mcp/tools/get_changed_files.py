from typing import Any

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

from sentinel_mcp.adapters.exceptions import GitHubAdapterError
from sentinel_mcp.app import AppContext, mcp
from sentinel_mcp.schema import ChangedFile


class ChangedFileResult(BaseModel):
    files: list[ChangedFile]


def validate_inputs(repository: str, pull_number: int) -> None:
    parts = repository.strip().split("/")
    if len(parts) != 2 or not all(parts):
        raise ToolError("repository must be in 'owner/repo' format")
    if pull_number < 1:
        raise ToolError("pull_number must be >= 1")

#already tested in backend
def _normalize_changed_file(raw_file: dict[str, Any]) -> ChangedFile:
    return ChangedFile(
        path=raw_file["filename"],
        status=raw_file["status"],
        additions=raw_file["additions"],
        deletions=raw_file["deletions"],
        patch=raw_file.get("patch"),
        previous_path=raw_file.get("previous_filename"),
    )


@mcp.tool()
async def get_changed_files(
    repository: str, pull_number: int, ctx: Context[AppContext]
) -> ChangedFileResult:
    """Return normalized changed files for a pull request ('owner/repo' format)."""

    validate_inputs(repository, pull_number)
    gh = ctx.request_context.lifespan_context.github

    try:
        raw_files = await gh.get_pr_files(repository, pull_number)
    except GitHubAdapterError as ex:
        print(ex)
        raise ToolError(ex.message) from ex

    return ChangedFileResult(
        files=[_normalize_changed_file(item) for item in raw_files]
    )
