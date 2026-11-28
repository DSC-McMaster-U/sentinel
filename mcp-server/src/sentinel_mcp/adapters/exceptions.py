class GitHubAdapterError(Exception):
    """Base error for GitHub adapter failures."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class GitHubNotFoundError(GitHubAdapterError):
    """Raised when a repository or pull request does not exist or is inaccessible."""


class GitHubInvalidInputError(GitHubAdapterError):
    """Raised when an invalid input was given to any of the adapter's methods."""


class GitHubRateLimitError(GitHubAdapterError):
    """Raised when GitHub rejects requests due to rate limiting."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code)
        self.retry_after = retry_after


class GitHubAuthError(GitHubAdapterError):
    """Raised on 401/403 authentication or permission failures."""


class GitHubUpstreamError(GitHubAdapterError):
    """Raised on timeouts, connection errors, 5xx responses, or malformed JSON."""
