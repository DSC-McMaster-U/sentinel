from sentinel_mcp.adapters.exceptions import GitHubInvalidInputError


def validate_get_pr_files_inputs(repository: str, pull_number: int) -> None:
    parts = repository.strip().split("/")
    if len(parts) != 2 or not all(parts):
        raise GitHubInvalidInputError("repository must be in 'owner/repo' format")
    if pull_number < 1:
        raise GitHubInvalidInputError("pull_number must be >= 1")
