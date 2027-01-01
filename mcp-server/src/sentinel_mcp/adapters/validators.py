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
    if isinstance(pull_number, bool) or not isinstance(pull_number, int) or pull_number < 1:
        raise GitHubInvalidInputError("pull_number must be >= 1")
    return pull_number


def validate_expected_file_count(expected_file_count: int) -> int:
    if (
        isinstance(expected_file_count, bool)
        or not isinstance(expected_file_count, int)
        or expected_file_count < 0
    ):
        raise GitHubInvalidInputError("expected_file_count must be >= 0")
    return expected_file_count


def validate_ref(ref: str | None) -> str | None:
    if ref is None or ref == "":
        return None
    if not isinstance(ref, str):
        raise GitHubInvalidInputError("ref must be a valid git ref")

    cleaned = ref.strip()
    if (
        not cleaned
        or any(ch.isspace() for ch in cleaned)
        or any(part in (".", "..") for part in cleaned.split("/"))
    ):
        raise GitHubInvalidInputError("ref must be a valid git ref")

    return cleaned


def validate_path(path: str) -> str:
    if path.startswith("/"):
        raise GitHubInvalidInputError("path must not start with '/'")
    if any(segment in (".", "..") for segment in path.split("/")):
        raise GitHubInvalidInputError("path must not contain '.' or '..' segments")
    return path
