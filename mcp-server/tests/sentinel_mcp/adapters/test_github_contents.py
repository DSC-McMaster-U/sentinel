import base64

import httpx2
import pytest

from sentinel_mcp.adapters import (
    GitHubAdapter,
    GitHubInvalidInputError,
    GitHubNotFoundError,
    GitHubUpstreamError,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_adapter(response: httpx2.Response, captured: list | None = None):
    def handler(request: httpx2.Request) -> httpx2.Response:
        if captured is not None:
            captured.append(request)
        return response

    return GitHubAdapter(token="", transport=httpx2.MockTransport(handler))


@pytest.mark.anyio
async def test_list_directory_requests_contents_at_ref():
    captured: list[httpx2.Request] = []
    entries = [{"name": "ci.yml", "type": "file", "size": 3}]

    async with make_adapter(httpx2.Response(200, json=entries), captured) as gh:
        result = await gh.list_directory("o/r", ".github/workflows", ref="abc123")

    assert result == entries
    assert captured[0].method == "GET"
    assert str(captured[0].url) == (
        "https://api.github.com/repos/o/r/contents/.github/workflows?ref=abc123"
    )


@pytest.mark.anyio
async def test_list_directory_omits_ref_when_not_given():
    captured: list[httpx2.Request] = []

    async with make_adapter(httpx2.Response(200, json=[]), captured) as gh:
        await gh.list_directory("o/r", ".github/workflows")

    assert captured[0].url.query == b""


@pytest.mark.anyio
@pytest.mark.parametrize("payload", [{"type": "file"}, ["not-a-dict"]])
async def test_list_directory_rejects_unexpected_shape(payload):
    async with make_adapter(httpx2.Response(200, json=payload)) as gh:
        with pytest.raises(GitHubUpstreamError, match="directory listing"):
            await gh.list_directory("o/r", ".github/workflows")


@pytest.mark.anyio
async def test_list_directory_raises_not_found_on_404():
    async with make_adapter(httpx2.Response(404, json={})) as gh:
        with pytest.raises(GitHubNotFoundError):
            await gh.list_directory("o/r", ".github/workflows")


@pytest.mark.anyio
async def test_list_directory_validates_repository():
    async with make_adapter(httpx2.Response(200, json=[])) as gh:
        with pytest.raises(GitHubInvalidInputError):
            await gh.list_directory("not-a-repo", ".github/workflows")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_path",
    ["/etc/passwd", "..", "../secrets.env", "a/../../secrets.env", "./ci.yml"],
)
async def test_list_directory_rejects_path_traversal(bad_path):
    async with make_adapter(httpx2.Response(200, json=[])) as gh:
        with pytest.raises(GitHubInvalidInputError, match="path"):
            await gh.list_directory("o/r", bad_path)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_path",
    ["/etc/passwd", "..", "../secrets.env"],
)
async def test_get_file_content_rejects_path_traversal(bad_path):
    async with make_adapter(httpx2.Response(200, json={})) as gh:
        with pytest.raises(GitHubInvalidInputError, match="path"):
            await gh.get_file_content("o/r", bad_path)


@pytest.mark.anyio
async def test_get_file_content_decodes_base64():
    text = "name: CI\non: [push]\n" * 10
    # GitHub wraps base64 content across several lines
    encoded = base64.encodebytes(text.encode()).decode()
    payload = {"encoding": "base64", "content": encoded}

    async with make_adapter(httpx2.Response(200, json=payload)) as gh:
        assert await gh.get_file_content("o/r", "a.yml") == text


@pytest.mark.anyio
async def test_get_file_content_escapes_special_characters_in_path():
    captured: list[httpx2.Request] = []
    payload = {"encoding": "base64", "content": ""}

    async with make_adapter(httpx2.Response(200, json=payload), captured) as gh:
        await gh.get_file_content("o/r", "dir/a?b#c.yml", ref="main")

    assert str(captured[0].url) == (
        "https://api.github.com/repos/o/r/contents/dir/a%3Fb%23c.yml?ref=main"
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"encoding": "none", "content": ""},
        {"encoding": "base64"},
        {"encoding": "base64", "content": "abc"},
    ],
)
async def test_get_file_content_rejects_unexpected_response(payload):
    async with make_adapter(httpx2.Response(200, json=payload)) as gh:
        with pytest.raises(GitHubUpstreamError, match="file content"):
            await gh.get_file_content("o/r", "a.yml")


@pytest.mark.anyio
async def test_get_file_content_rejects_invalid_base64_instead_of_returning_empty():
    # Without validate=True, b64decode silently drops invalid characters and
    # can return b"" instead of raising, hiding a malformed upstream response.
    payload = {"encoding": "base64", "content": "not valid base64!!!"}

    async with make_adapter(httpx2.Response(200, json=payload)) as gh:
        with pytest.raises(GitHubUpstreamError, match="file content"):
            await gh.get_file_content("o/r", "a.yml")
