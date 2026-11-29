from sentinel_mcp.adapters.exceptions import GitHubInvalidInputError


def validate_repo(repository: str) -> str:
    cleaned = repository.strip()
    parts = cleaned.split("/")
    if (
        len(parts) != 2
        or not all(parts)
        or any(part in (".", "..") or any(ch.isspace() for ch in part) for part in parts)
    ):
        raise GitHubInvalidInputError("repository must be in 'owner/repo' format")
    
    return cleaned


def validate_pull_number(pull_number: int) -> int:
    if isinstance(pull_number, bool) or pull_number < 1:
        raise GitHubInvalidInputError("pull_number must be >= 1")
    return pull_number
