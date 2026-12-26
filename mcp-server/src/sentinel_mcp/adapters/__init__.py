"""Adapters for external data sources used by MCP tools."""

from .exceptions import (
    GitHubAdapterError,
    GitHubAuthError,
    GitHubInvalidInputError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
)
from .github import GitHubAdapter

__all__ = [
    "GitHubAdapter",
    "GitHubAdapterError",
    "GitHubAuthError",
    "GitHubInvalidInputError",
    "GitHubNotFoundError",
    "GitHubRateLimitError",
    "GitHubUpstreamError",
]
