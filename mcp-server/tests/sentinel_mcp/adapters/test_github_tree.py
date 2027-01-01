import httpx2
import pytest

from sentinel_mcp.adapters import (
    GitHubAdapter,
    GitHubAuthError,
    GitHubInvalidInputError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_adapter(response: httpx2.Response, captured: list[httpx2.Request] | None = None):
    def handler(request: httpx2.Request) -> httpx2.Response:
        if captured is not None:
            captured.append(request)
        return response

    return GitHubAdapter(token="", transport=httpx2.MockTransport(handler))


@pytest.mark.anyio
@pytest.mark.parametrize("ref", [None, ""], ids=["none", "empty"])
async def test_get_repo_tree_defaults_to_head_and_recursive(ref):
    captured: list[httpx2.Request] = []
    payload = {
        "sha": "abc123",
        "tree": [{"path": "package.json", "mode": "100644", "type": "blob", "size": 42}],
        "truncated": False,
    }

    async with make_adapter(httpx2.Response(200, json=payload), captured) as gh:
        result = (
            await gh.get_repo_tree("o/r")
            if ref is None
            else await gh.get_repo_tree("o/r", ref=ref)
        )

    assert result == payload
    assert len(captured) == 1
    assert captured[0].method == "GET"
    assert (
        str(captured[0].url)
        == "https://api.github.com/repos/o/r/git/trees/HEAD?recursive=1"
    )


@pytest.mark.anyio
async def test_get_repo_tree_encodes_ref_with_special_characters():
    captured: list[httpx2.Request] = []
    payload = {"tree": [], "truncated": False}

    async with make_adapter(httpx2.Response(200, json=payload), captured) as gh:
        await gh.get_repo_tree("o/r", ref="feat/14#test")

    assert (
        str(captured[0].url)
        == "https://api.github.com/repos/o/r/git/trees/feat%2F14%23test?recursive=1"
    )


@pytest.mark.anyio
async def test_get_repo_tree_omits_recursive_param_when_false():
    captured: list[httpx2.Request] = []
    payload = {"tree": [], "truncated": False}

    async with make_adapter(httpx2.Response(200, json=payload), captured) as gh:
        await gh.get_repo_tree("o/r", recursive=False, ref="main")

    assert captured[0].url.query == b""
    assert str(captured[0].url) == "https://api.github.com/repos/o/r/git/trees/main"


@pytest.mark.anyio
async def test_get_repo_tree_raises_not_found_on_404():
    async with make_adapter(httpx2.Response(404, json={"message": "Not Found"})) as gh:
        with pytest.raises(GitHubNotFoundError) as exc_info:
            await gh.get_repo_tree("o/r", ref="missing-ref")

    assert exc_info.value.status_code == 404
    assert "o/r" in exc_info.value.message
    assert "missing-ref" in exc_info.value.message


@pytest.mark.anyio
async def test_get_repo_tree_raises_upstream_on_409_empty_repo():
    async with make_adapter(
        httpx2.Response(409, json={"message": "Git Repository is empty."})
    ) as gh:
        with pytest.raises(GitHubUpstreamError) as exc_info:
            await gh.get_repo_tree("o/r")

    assert exc_info.value.status_code == 409


@pytest.mark.anyio
async def test_get_repo_tree_validates_repository():
    captured: list[httpx2.Request] = []

    async with make_adapter(
        httpx2.Response(200, json={"tree": [], "truncated": False}), captured
    ) as gh:
        with pytest.raises(GitHubInvalidInputError):
            await gh.get_repo_tree("not-a-repo")

    assert captured == []


@pytest.mark.anyio
@pytest.mark.parametrize("bad_ref", [".", "..", " . ", " .. ", "./main", "main/..", "   "])
async def test_get_repo_tree_rejects_invalid_ref(bad_ref):
    captured: list[httpx2.Request] = []

    async with make_adapter(
        httpx2.Response(200, json={"tree": [], "truncated": False}), captured
    ) as gh:
        with pytest.raises(GitHubInvalidInputError, match="ref"):
            await gh.get_repo_tree("o/r", ref=bad_ref)

    assert captured == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"truncated": False},
        {"tree": []},
        {"tree": [], "truncated": "false"},
        {"tree": {}, "truncated": False},
        {"tree": ["not-a-dict"], "truncated": False},
    ],
)
async def test_get_repo_tree_rejects_unexpected_payload_shapes(payload):
    async with make_adapter(httpx2.Response(200, json=payload)) as gh:
        with pytest.raises(GitHubUpstreamError, match="repository tree"):
            await gh.get_repo_tree("o/r")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status_code", "expected_error"),
    [
        (401, GitHubAuthError),
        (429, GitHubRateLimitError),
        (500, GitHubUpstreamError),
    ],
)
async def test_get_repo_tree_maps_http_errors(status_code, expected_error):
    async with make_adapter(httpx2.Response(status_code, json={"message": "error"})) as gh:
        with pytest.raises(expected_error) as exc_info:
            await gh.get_repo_tree("o/r")

    assert exc_info.value.status_code == status_code
