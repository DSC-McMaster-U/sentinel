from sentinel_mcp.adapters import GitHubAdapter
import asyncio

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

    return normalize_pull_request(raw_repo, raw_pr, raw_files)
