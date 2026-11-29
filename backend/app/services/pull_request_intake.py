from sentinel_mcp.adapters import GithubAdapter

from app.github.normalization import normalize_pull_request
from app.schemas.pull_request import PullRequestInput

async def fetch_pull_request(
    adapter: GithubAdapter,
    repository: str,
    pull_number: int) -> PullRequestInput:

    raw_repo = await adapter.get_repoistory(repository),
    raw_pr = await adapter.get_pr(repository, pull_number), 
    raw_files = await adapter.get_pr_files(repository, pull_number)

    return normalize_pull_request(raw_repo, raw_pr, raw_files)
