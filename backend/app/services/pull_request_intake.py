import asyncio

from pydantic import ValidationError
from sentinel_mcp.adapters import GitHubAdapter, GitHubUpstreamError

from app.github.normalization import normalize_pull_request
from app.schemas.pull_request import PullRequestInput


async def fetch_pull_request(
    adapter: GitHubAdapter,
    repository: str,
    pull_number: int) -> PullRequestInput:

    #Can occur concurrently
    raw_repo, raw_pr = await asyncio.gather(adapter.get_repository(repository), adapter.get_pr(repository, pull_number) )

    raw_files = await adapter.get_pr_files(
        repository, 
        pull_number,
        expected_file_count=raw_pr.get("changed_files"))
    try:
        return normalize_pull_request(raw_repo, raw_pr, raw_files)
    except(KeyError, TypeError, ValidationError) as exc:
        raise GitHubUpstreamError(
            "GitHub returned incomplete or invalid pull request data for normalization"
        ) from exc
