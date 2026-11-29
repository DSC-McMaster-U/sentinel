"""Adapters for external data sources used by MCP tools."""

from .exceptions import (
    GitHubAdapterError,
    GitHubAuthError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
    GitHubInvalidInputError,
)
from .github import GitHubAdapter

__all__ = [
    "GitHubAdapter",
    "GitHubAdapterError",
    "GitHubUpstreamError",
    "GitHubRateLimitError",
    "GitHubNotFoundError",
    "GitHubAuthError",
    "GitHubInvalidInputError",
]
