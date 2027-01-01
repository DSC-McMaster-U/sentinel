import base64
import binascii
import os
import re
from types import TracebackType
from typing import Any, Self
from urllib.parse import quote

import httpx2

from sentinel_mcp.adapters.exceptions import (
    GitHubAuthError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
)
from sentinel_mcp.adapters.validators import (
    validate_expected_file_count,
    validate_path,
    validate_pull_number,
    validate_ref,
    validate_repo,
)


class GitHubAdapter:
    http_client: httpx2.AsyncClient

    def __init__(
        self,
        token: str | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        resolved_token = token if token is not None else os.environ.get("GITHUB_TOKEN")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
        }
        if resolved_token:
            headers["Authorization"] = f"Bearer {resolved_token}"

        self.http_client = httpx2.AsyncClient(
            headers=headers,
            timeout=15.0,
            base_url="https://api.github.com",
            transport=transport,
        )

    async def get_pr_files(
        self,
        repo: str,
        pull_number: int,
        expected_file_count: int | None = None,
    ) -> list[dict[str, Any]]:
        repo = validate_repo(repo)
        validate_pull_number(pull_number)
        if expected_file_count is not None:
            validate_expected_file_count(expected_file_count)

        files: list[dict[str, Any]] = []
        next_url: str | None = f"/repos/{repo}/pulls/{pull_number}/files"
        params: dict[str, Any] | None = {"per_page": 100}
        max_pages = 30
        current_page = 1

        while current_page <= max_pages and next_url is not None:
            res = await self._get(
                next_url,
                params=params,
                not_found_message=f"Pull request #{pull_number} in '{repo}' was not found.",
            )

            try:
                page = res.json()
            except ValueError as ex:
                raise GitHubUpstreamError("GitHub API returned malformed JSON.") from ex

            if not isinstance(page, list) or (
                isinstance(page, list)
                and not all(isinstance(item, dict) for item in page)
            ):
                raise GitHubUpstreamError("Expected a JSON array for PR changed files.")

            files.extend(page)

            next_url = res.links.get("next", {}).get("url")

            if next_url and not next_url.startswith("https://api.github.com/"):
                raise GitHubUpstreamError(
                    "GitHub pull request page pagination next url is invalid."
                )

            params = None
            current_page += 1

        if next_url is not None:
            raise GitHubUpstreamError(
                f"Pull request #{pull_number} in '{repo}' exceeded the pagination limit ({max_pages} pages)."
            )

        if expected_file_count is not None and len(files) < expected_file_count:
            raise GitHubUpstreamError(
                f"Pull request #{pull_number} in '{repo}' returned truncated changed files "
                f"({len(files)} of {expected_file_count})."
            )

        return files

    async def get_repository(self, repo: str) -> dict[str, Any]:
        repo = validate_repo(repo)

        data = await self._get_json(
            f"/repos/{repo}", not_found_message=f"Repository '{repo}' was not found"
        )
        if not isinstance(data, dict):
            raise GitHubUpstreamError(
                "Expected a JSON object for a repository metadata."
            )
        return data

    async def get_pr(self, repo: str, pull_number: int) -> dict[str, Any]:
        repo = validate_repo(repo)
        validate_pull_number(pull_number)

        data = await self._get_json(
            f"/repos/{repo}/pulls/{pull_number}",
            not_found_message=f"Pull request #{pull_number} in '{repo}' was not found.",
        )
        if not isinstance(data, dict):
            raise GitHubUpstreamError(
                "Expected a JSON object for a pull request metadata."
            )

        return data

    async def list_directory(
        self, repo: str, path: str, ref: str | None = None
    ) -> list[dict[str, Any]]:
        """List one repository directory. An empty path lists the root.

        ref is a branch, tag, or commit SHA; agents reviewing a pull request
        should pass the PR head commit SHA so results reflect the PR's code.
        """
        data = await self._get_contents(repo, path, ref)
        if not isinstance(data, list) or not all(isinstance(i, dict) for i in data):
            raise GitHubUpstreamError("Expected a directory listing from GitHub.")
        return data

    async def get_file_content(
        self, repo: str, path: str, ref: str | None = None
    ) -> str:
        """Return one repository file as text. GitHub inlines files up to 1 MB.

        ref is a branch, tag, or commit SHA; agents reviewing a pull request
        should pass the PR head commit SHA so results reflect the PR's code.
        """
        data = await self._get_contents(repo, path, ref)
        error_message = "Unexpected file content response from GitHub."
        if (
            not isinstance(data, dict)
            or data.get("encoding") != "base64"
            or not isinstance(data.get("content"), str)
        ):
            raise GitHubUpstreamError(error_message)
        try:
            # GitHub wraps base64 content across multiple lines; strip the
            # whitespace before a strict decode so wrapping isn't mistaken
            # for invalid content, while still rejecting genuinely malformed
            # base64 instead of silently truncating it.
            content = re.sub(r"\s", "", data["content"])
            raw = base64.b64decode(content, validate=True)
        except (ValueError, binascii.Error) as ex:
            raise GitHubUpstreamError(error_message) from ex
        return raw.decode("utf-8", errors="replace")

    async def _get_contents(self, repo: str, path: str, ref: str | None) -> Any:
        repo = validate_repo(repo)
        path = validate_path(path)
        return await self._get_json(
            f"/repos/{repo}/contents/{quote(path)}",
            params={"ref": ref} if ref else None,
            not_found_message=f"'{path}' was not found in '{repo}'.",
        )

    async def get_repo_tree(
        self, repo: str, recursive: bool = True, ref: str | None = None
    ) -> dict[str, Any]:
        repo = validate_repo(repo)
        raw_ref = validate_ref(ref) or "HEAD"
        tree_ref = quote(raw_ref, safe="")

        data = await self._get_json(
            f"/repos/{repo}/git/trees/{tree_ref}",
            params={"recursive": "1"} if recursive else None,
            not_found_message=f"Repository '{repo}' or ref '{raw_ref}' was not found.",
        )

        if (
            not isinstance(data, dict)
            or "tree" not in data
            or "truncated" not in data
            or not isinstance(data["truncated"], bool)
            or not isinstance(data["tree"], list)
            or not all(isinstance(item, dict) for item in data["tree"])
        ):
            raise GitHubUpstreamError("Expected a JSON object for a repository tree.")

        return data

    async def _get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        not_found_message: str = "GitHub resource was not found.",
    ):
        """HTTP Helper for fetching json from the GitHub API, as well as handling exceptions"""
        try:
            res = await self.http_client.get(url, params=params)
            res.raise_for_status()
            return res
        except httpx2.HTTPStatusError as ex:
            status = ex.response.status_code

            if status == 404:
                raise GitHubNotFoundError(
                    not_found_message,
                    status_code=status,
                ) from ex
            if status == 429 or (
                status == 403
                and ex.response.headers.get("X-RateLimit-Remaining") == "0"
            ):
                retry_after = ex.response.headers.get("Retry-After")

                raise GitHubRateLimitError(
                    "GitHub API rate limit exceeded.",
                    status_code=status,
                    retry_after=int(retry_after)
                    if retry_after and retry_after.isdigit()
                    else None,
                ) from ex

            if status in (401, 403):
                raise GitHubAuthError(
                    f"GitHub API rejected credentials ({status}).",
                    status_code=status,
                ) from ex
            raise GitHubUpstreamError(
                f"GitHub API returned HTTP {status}.",
                status_code=status,
            ) from ex
        except httpx2.ConnectError as ex:
            raise GitHubUpstreamError(
                "GitHub API failed to establish connection."
            ) from ex
        except httpx2.TimeoutException as ex:
            raise GitHubUpstreamError("GitHub API request timed out.") from ex
        except httpx2.RequestError as ex:
            raise GitHubUpstreamError("GitHub API request failed.") from ex

    async def _get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        not_found_message: str = "GitHub resource was not found.",
    ):
        """HTTP Helper for fetching json from the GitHub API, as well as handling json"""
        res = await self._get(url, params=params, not_found_message=not_found_message)
        try:
            return res.json()
        except ValueError as ex:
            raise GitHubUpstreamError(
                "GitHub API returned malformed JSON.",
                status_code=res.status_code,
            ) from ex

    async def aclose(self) -> None:
        """Closes the async http client"""
        await self.http_client.aclose()

    async def __aenter__(self) -> Self:
        """Allows for 'async with GitHubAdapter() as gh' syntax"""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.aclose()
