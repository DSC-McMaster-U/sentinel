import asyncio

from pydantic import ValidationError
from sentinel_mcp.adapters import GitHubAdapter, GitHubUpstreamError

from app.github.normalization import normalize_pull_request
from app.schemas.pull_request import PullRequestInput


async def fetch_pull_request(
    adapter: GitHubAdapter,
    repository: str,
    pull_number: int,
) -> PullRequestInput:

    #Concurrent lookup
    raw_repo, raw_pr = await asyncio.gather(
        adapter.get_repository(repository),
        adapter.get_pr(repository, pull_number),
    )

    #Specific error for changed files
    expected_count = raw_pr.get("changed_files")
    if "changed_files" in raw_pr and (type(expected_count) is not int or expected_count < 0):
        raise GitHubUpstreamError("GitHub returned an invalid changed_files count.")

    raw_files = await adapter.get_pr_files(repository, pull_number, expected_file_count=expected_count)
    try:
        result = normalize_pull_request(raw_repo, raw_pr, raw_files)
    except (KeyError, TypeError, ValidationError) as exc:
        raise GitHubUpstreamError(
            "GitHub returned incomplete or invalid pull request data for normalization"
        ) from exc

    latest_pr = await adapter.get_pr(repository, pull_number)

    #Check that head.sha matches latest PR
    try:
        latest_head = latest_pr["head"]["sha"]
    except (KeyError, TypeError) as exc:
        raise GitHubUpstreamError("GitHub returned an invalid PR head SHA.") from exc
    if not isinstance(latest_head, str) or not latest_head:
        raise GitHubUpstreamError("GitHub returned an invalid PR head SHA.")
    if latest_head != result.head_sha:
        raise GitHubUpstreamError("The PR head changed during intake. Retry the request.")

    return result
