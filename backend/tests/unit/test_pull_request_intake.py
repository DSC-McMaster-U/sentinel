"""Offline tests for orchestration of GitHub retrieval and normalization."""

import asyncio
from unittest.mock import Mock, call

import pytest
from pydantic import ValidationError
from sentinel_mcp.adapters import (
    GitHubAdapter,
    GitHubAuthError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
)

from app.schemas.pull_request import PullRequestInput
from app.services.pull_request_intake import fetch_pull_request


@pytest.fixture
def adapter():
    # Mock creates AsyncMock methods for the adapter's async methods.
    fake = Mock(spec=GitHubAdapter)
    fake.get_repository.return_value = {
        "owner": {"login": "owner"},
        "name": "repo",
        "full_name": "owner/repo",
        "html_url": "https://github.com/owner/repo",
        "default_branch": "main",
    }
    fake.get_pr.return_value = {
        "number": 42,
        "title": "Update dependencies",
        "body": None,
        "user": {"login": "contributor"},
        "base": {"ref": "main", "sha": "base123"},
        "head": {"ref": "update", "sha": "head456"},
        "html_url": "https://github.com/owner/repo/pull/42",
        "created_at": "2026-11-10T12:00:00Z",
        "updated_at": "2026-11-11T12:00:00Z",
        "changed_files": 1,
    }
    fake.get_pr_files.return_value = [
        {"filename": "package.json", "status": "modified", "additions": 2, "deletions": 1}
    ]
    return fake


def test_fetch_pull_request_normalizes_data_and_forwards_arguments(adapter):
    result = asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    assert isinstance(result, PullRequestInput)
    assert result.repository.full_name == "owner/repo"
    assert result.pr_number == 42
    assert result.title == "Update dependencies"
    assert result.head_sha == "head456"
    assert result.files_changed[0].path == "package.json"
    adapter.get_repository.assert_awaited_once_with("owner/repo")
    assert adapter.get_pr.await_args_list == [call("owner/repo", 42)] * 2
    adapter.get_pr_files.assert_awaited_once_with(
        "owner/repo", 42, expected_file_count=1
    )
    # The service borrows the caller's adapter; it must not close it.
    adapter.aclose.assert_not_called()


@pytest.mark.parametrize("count", [None, 0])
def test_fetch_pull_request_handles_missing_or_zero_file_count(adapter, count):
    if count is None:
        del adapter.get_pr.return_value["changed_files"]
    else:
        adapter.get_pr.return_value["changed_files"] = count
    adapter.get_pr_files.return_value = []

    result = asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    assert result.files_changed == []
    adapter.get_pr_files.assert_awaited_once_with(
        "owner/repo", 42, expected_file_count=count
    )


@pytest.mark.parametrize("method", ["get_repository", "get_pr", "get_pr_files"])
@pytest.mark.parametrize(
    "error_type",
    [GitHubAuthError, GitHubNotFoundError, GitHubRateLimitError, GitHubUpstreamError],
)
def test_fetch_pull_request_preserves_adapter_errors(adapter, method, error_type):
    error = error_type("GitHub request failed", status_code=403)
    getattr(adapter, method).side_effect = error

    with pytest.raises(error_type) as caught:
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    assert caught.value is error
    # Metadata requests run concurrently; either can start before the other fails.
    # File retrieval must wait until both metadata requests succeed.
    if method != "get_pr_files":
        adapter.get_pr_files.assert_not_awaited()


def test_fetch_pull_request_rejects_truncated_file_retrieval(adapter):
    adapter.get_pr.return_value["changed_files"] = 3100
    error = GitHubUpstreamError("GitHub returned an incomplete file list")
    adapter.get_pr_files.side_effect = error

    with pytest.raises(GitHubUpstreamError) as caught:
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    assert caught.value is error
    adapter.get_pr_files.assert_awaited_once_with(
        "owner/repo", 42, expected_file_count=3100
    )


def test_fetch_pull_request_wraps_missing_metadata(adapter):
    del adapter.get_pr.return_value["head"]

    with pytest.raises(GitHubUpstreamError, match="incomplete or invalid") as caught:
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    assert isinstance(caught.value.__cause__, KeyError)
    assert caught.value.__cause__.args == ("head",)


def test_fetch_pull_request_wraps_invalid_metadata(adapter):
    adapter.get_pr.return_value["number"] = 0

    with pytest.raises(GitHubUpstreamError, match="incomplete or invalid") as caught:
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    cause = caught.value.__cause__
    assert isinstance(cause, ValidationError)
    assert cause.errors()[0]["loc"] == ("pr_number",)


def test_fetch_pull_request_wraps_invalid_nested_structure(adapter):
    adapter.get_pr.return_value["user"] = None

    with pytest.raises(GitHubUpstreamError, match="incomplete or invalid") as caught:
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    assert isinstance(caught.value.__cause__, TypeError)


def test_fetch_pull_request_wraps_invalid_file_data(adapter):
    adapter.get_pr_files.return_value = [
        {"filename": "new.py", "status": "renamed", "additions": 0, "deletions": 0}
    ]

    with pytest.raises(GitHubUpstreamError, match="incomplete or invalid") as caught:
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    cause = caught.value.__cause__
    assert isinstance(cause, ValidationError)
    assert "previous_path" in str(cause)


@pytest.mark.parametrize("count", [None, True, -1, "1", 1.5])
def test_fetch_pull_request_rejects_invalid_upstream_file_count(adapter, count):
    adapter.get_pr.return_value["changed_files"] = count

    with pytest.raises(GitHubUpstreamError, match="invalid changed_files"):
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))

    adapter.get_pr_files.assert_not_awaited()


def test_fetch_pull_request_rejects_head_change(adapter):
    first_pr = adapter.get_pr.return_value

    def recheck_pr():
        adapter.get_pr_files.assert_awaited_once()
        return {**first_pr, "head": {"ref": "update", "sha": "new789"}}

    async def get_pr(*args):
        if adapter.get_pr.await_count == 1:
            return first_pr
        return recheck_pr()

    adapter.get_pr.side_effect = get_pr

    with pytest.raises(GitHubUpstreamError, match="head changed"):
        asyncio.run(fetch_pull_request(adapter, "owner/repo", 42))
