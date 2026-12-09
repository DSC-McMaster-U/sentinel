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


def test_get_pr_files_uses_token_from_env(monkeypatch):
    # arrange
    fake_token = "fake-token"
    monkeypatch.setenv("GITHUB_TOKEN", fake_token)

    # act
    adapter = GitHubAdapter()
    # assert
    assert adapter.http_client.headers["Authorization"] == f"Bearer {fake_token}"


@pytest.mark.anyio
async def test_get_pr_files_sends_expected_request_and_returns_json(monkeypatch):
    # arrange
    captured: list[httpx2.Request] = []
    fake_payload = [
        {
            "filename": "package.json",
            "status": "modified",
            "additions": 1,
            "deletions": 1,
            "patch": '@@ -1 +1 @@\n- "a": "1"\n+ "a": "2"',
        }
    ]
    fake_repo = "johnny/test"

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured.append(request)
        # forcing the payload response into the http response
        return httpx2.Response(200, json=fake_payload)

    transport = httpx2.MockTransport(handler)
    adapter = GitHubAdapter(token="", transport=transport)

    # act
    try:
        files = await adapter.get_pr_files(fake_repo, 1)
    finally:
        await adapter.aclose()

    # assert
    assert files == fake_payload
    assert len(captured) == 1

    req = captured[0]
    assert req.method == "GET"
    assert (
        str(req.url)
        == f"https://api.github.com/repos/{fake_repo}/pulls/1/files?per_page=100"
    )
    assert req.headers["Accept"] == "application/vnd.github+json"
    assert "Authorization" not in req.headers  # since token=""


@pytest.mark.anyio
async def test_get_pr_files_raises_not_found_error_on_404():
    # arrange
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "Not Found"})

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))

    # act
    try:
        with pytest.raises(GitHubNotFoundError) as exc_info:
            await adapter.get_pr_files("DSC-McMaster-U/sentinel", 999)
        assert exc_info.value.status_code == 404
    finally:
        await adapter.aclose()


@pytest.mark.anyio
async def test_get_pr_files_raises_upstream_error_on_timeout():
    # arrange
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("timed out", request=request)

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))

    # act
    try:
        with pytest.raises(GitHubUpstreamError, match="timed out"):
            await adapter.get_pr_files("DSC-McMaster-U/sentinel", 42)
    finally:
        await adapter.aclose()







@pytest.mark.anyio
async def test__get_raises_not_found_on_404():
    # arrange
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "Not Found"})

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))

    try:
        with pytest.raises(GitHubNotFoundError):
            await adapter._get("")
    finally:
        await adapter.aclose()


@pytest.mark.anyio
async def test__get_raises_rate_limit_on_429():
    # arrange
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            429,
            json={"message": "Rate Limit"},
            headers={"Retry-After": "120"},
        )

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))

    try:
        with pytest.raises(GitHubRateLimitError) as exc_info:
            await adapter._get("")
        assert exc_info.value.status_code == 429
        assert exc_info.value.retry_after == 120
    finally:
        await adapter.aclose()


@pytest.mark.anyio
async def test__get_raises_rate_limit_on_403():
    # arrange
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            403,
            json={"message": "API rate limit exceeded"},
            headers={"X-RateLimit-Remaining": "0"},
        )

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))

    try:
        with pytest.raises(GitHubRateLimitError) as exc_info:
            await adapter._get("")
        assert exc_info.value.status_code == 403
        assert exc_info.value.retry_after is None
    finally:
        await adapter.aclose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "code, expected_error",
    [
        (401, GitHubAuthError),
        (403, GitHubAuthError),
    ],
)
async def test__get_raises_auth_error_on_401_403(code, expected_error):
    # arrange
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(code, json={"message": "Auth error"})

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))

    try:
        with pytest.raises(expected_error) as exc_info:
            await adapter._get("")
        assert exc_info.value.status_code == code
    finally:
        await adapter.aclose()


@pytest.mark.anyio
async def test__get_raises_upstream_as_default():
    # arrange
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, json={"message": "Internal Server Error"})

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))

    try:
        with pytest.raises(GitHubUpstreamError) as exc_info:
            await adapter._get("")
        assert exc_info.value.status_code == 500
    finally:
        await adapter.aclose()


@pytest.mark.anyio
async def test__get_raises_upstream_on_connect_error():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError):
            await adapter._get("/repos/owner/repo")


@pytest.mark.anyio
async def test__get_raises_upstream_on_request_error():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.RequestError("network error", request=request)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="request failed"):
            await adapter._get("/repos/owner/repo")


@pytest.mark.anyio
async def test__get_json_returns_parsed_payload():
    payload = {"id": 1, "name": "sentinel"}

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=payload)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        data = await adapter._get_json("/repos/DSC-McMaster-U/sentinel")

    assert data == payload


@pytest.mark.anyio
async def test__get_json_raises_upstream_on_malformed_json():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"{not-valid-json")

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="malformed JSON") as exc_info:
            await adapter._get_json("/repos/DSC-McMaster-U/sentinel")
        assert exc_info.value.status_code == 200


@pytest.mark.anyio
async def test_get_pr_files_paginates_across_multiple_pages():
    captured_urls: list[str] = []
    page_1 = [{"filename": f"file_{i}.py", "status": "added"} for i in range(100)]
    page_2 = [{"filename": f"file_{i}.py", "status": "modified"} for i in range(100, 125)]
    page_2_url = "https://api.github.com/repos/owner/repo/pulls/7/files?per_page=100&page=2"

    def handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        captured_urls.append(url)
        if len(captured_urls) == 1:
            return httpx2.Response(
                200,
                json=page_1,
                headers={"Link": f'<{page_2_url}>; rel="next"'},
            )
        return httpx2.Response(200, json=page_2)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        files = await adapter.get_pr_files("owner/repo", 7)

    assert len(files) == 125
    assert files == page_1 + page_2
    assert captured_urls == [
        "https://api.github.com/repos/owner/repo/pulls/7/files?per_page=100",
        page_2_url,
    ]


@pytest.mark.anyio
async def test_get_pr_files_raises_upstream_when_exceeding_max_pages():
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        next_url = f"https://api.github.com/repos/owner/repo/pulls/1/files?per_page=100&page={calls + 1}"
        return httpx2.Response(
            200,
            json=[{"filename": f"f_{calls}.py"}],
            headers={"Link": f'<{next_url}>; rel="next"'},
        )

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="pagination limit"):
            await adapter.get_pr_files("owner/repo", 1)

    assert calls == 30


@pytest.mark.anyio
async def test_get_pr_files_allows_exact_max_pages_without_next_link():
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        headers = {}
        if calls < 30:
            next_url = f"https://api.github.com/repos/owner/repo/pulls/1/files?per_page=100&page={calls + 1}"
            headers["Link"] = f'<{next_url}>; rel="next"'
        return httpx2.Response(
            200,
            json=[{"filename": f"f_{calls}.py"}],
            headers=headers,
        )

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        files = await adapter.get_pr_files("owner/repo", 1)

    assert calls == 30
    assert len(files) == 30


@pytest.mark.anyio
async def test_get_pr_files_raises_upstream_when_truncated_against_expected_file_count():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json=[{"filename": "file_1.py"}, {"filename": "file_2.py"}],
        )

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="truncated changed files"):
            await adapter.get_pr_files("owner/repo", 1, expected_file_count=3500)


@pytest.mark.anyio
async def test_get_pr_files_succeeds_when_matching_expected_file_count():
    payload = [{"filename": "file_1.py"}, {"filename": "file_2.py"}]

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=payload)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        files = await adapter.get_pr_files("owner/repo", 1, expected_file_count=2)

    assert files == payload


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_next_url",
    [
        "https://evil.example.com/repos/owner/repo/pulls/1/files?page=2",
        "https://api.github.com.evil.com/repos/owner/repo/pulls/1/files?page=2",
        "http://api.github.com/repos/owner/repo/pulls/1/files?page=2",
    ],
)
async def test_get_pr_files_raises_upstream_on_invalid_pagination_url(bad_next_url):
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(
            200,
            json=[{"filename": "file_1.py"}],
            headers={"Link": f'<{bad_next_url}>; rel="next"'},
        )

    async with GitHubAdapter(
        token="secret-token", transport=httpx2.MockTransport(handler)
    ) as adapter:
        with pytest.raises(GitHubUpstreamError, match="next url is invalid"):
            await adapter.get_pr_files("owner/repo", 1)

    assert calls == 1


@pytest.mark.anyio
async def test_get_pr_files_raises_upstream_on_malformed_json():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"not-json")

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="malformed JSON"):
            await adapter.get_pr_files("owner/repo", 1)


@pytest.mark.anyio
@pytest.mark.parametrize("bad_payload", [{"message": "not a list"}, ["not-a-dict"]])
async def test_get_pr_files_raises_upstream_on_non_dict_entries(bad_payload):
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=bad_payload)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="Expected a JSON array"):
            await adapter.get_pr_files("owner/repo", 1)


@pytest.mark.anyio
async def test_get_pr_files_rejects_invalid_inputs_without_request():
    called = False

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal called
        called = True
        return httpx2.Response(200, json=[])

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubInvalidInputError):
            await adapter.get_pr_files("invalid-repo", 1)
        with pytest.raises(GitHubInvalidInputError):
            await adapter.get_pr_files("owner/repo", 0)
        with pytest.raises(GitHubInvalidInputError):
            await adapter.get_pr_files("owner/repo", 1, expected_file_count=-1)
        with pytest.raises(GitHubInvalidInputError):
            await adapter.get_pr_files("owner/repo", 1, expected_file_count="5")  # type: ignore[arg-type]
        with pytest.raises(GitHubInvalidInputError):
            await adapter.get_repository("invalid-repo")
        with pytest.raises(GitHubInvalidInputError):
            await adapter.get_pr("invalid-repo", 1)
        with pytest.raises(GitHubInvalidInputError):
            await adapter.get_pr("owner/repo", 0)

    assert called is False


@pytest.mark.anyio
async def test_get_repository_sends_expected_request_and_returns_json():
    captured: list[httpx2.Request] = []
    fake_repo_payload = {
        "name": "sentinel",
        "full_name": "DSC-McMaster-U/sentinel",
        "html_url": "https://github.com/DSC-McMaster-U/sentinel",
        "default_branch": "main",
        "owner": {"login": "DSC-McMaster-U"},
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured.append(request)
        return httpx2.Response(200, json=fake_repo_payload)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        data = await adapter.get_repository("DSC-McMaster-U/sentinel")

    assert data == fake_repo_payload
    assert len(captured) == 1
    assert captured[0].method == "GET"
    assert str(captured[0].url) == "https://api.github.com/repos/DSC-McMaster-U/sentinel"


@pytest.mark.anyio
async def test_get_repository_raises_not_found_on_404():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "Not Found"})

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubNotFoundError, match="missing/repo") as exc_info:
            await adapter.get_repository("missing/repo")
        assert exc_info.value.status_code == 404


@pytest.mark.anyio
async def test_get_repository_raises_upstream_on_non_dict_json():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=["unexpected"])

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="Expected a JSON object"):
            await adapter.get_repository("owner/repo")


@pytest.mark.anyio
async def test_get_repository_raises_upstream_on_malformed_json():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"invalid-json")

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="malformed JSON"):
            await adapter.get_repository("owner/repo")


@pytest.mark.anyio
async def test_get_pr_sends_expected_request_and_returns_json():
    captured: list[httpx2.Request] = []
    fake_pr_payload = {
        "number": 14,
        "title": "GitHub PR intake",
        "html_url": "https://github.com/DSC-McMaster-U/sentinel/pull/14",
        "user": {"login": "twitocode"},
        "base": {"ref": "main", "sha": "abc123"},
        "head": {"ref": "feat/14", "sha": "def456"},
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured.append(request)
        return httpx2.Response(200, json=fake_pr_payload)

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        data = await adapter.get_pr("DSC-McMaster-U/sentinel", 14)

    assert data == fake_pr_payload
    assert len(captured) == 1
    assert captured[0].method == "GET"
    assert str(captured[0].url) == "https://api.github.com/repos/DSC-McMaster-U/sentinel/pulls/14"


@pytest.mark.anyio
async def test_get_pr_raises_not_found_on_404():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "Not Found"})

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubNotFoundError) as exc_info:
            await adapter.get_pr("DSC-McMaster-U/sentinel", 999)
        assert exc_info.value.status_code == 404


@pytest.mark.anyio
async def test_get_pr_raises_upstream_on_non_dict_json():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=["unexpected"])

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="Expected a JSON object"):
            await adapter.get_pr("owner/repo", 1)


@pytest.mark.anyio
async def test_get_pr_raises_upstream_on_malformed_json():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"invalid-json")

    async with GitHubAdapter(token="", transport=httpx2.MockTransport(handler)) as adapter:
        with pytest.raises(GitHubUpstreamError, match="malformed JSON"):
            await adapter.get_pr("owner/repo", 1)


@pytest.mark.anyio
async def test_async_context_manager_closes_client_on_exit_and_error():
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={})

    adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))
    async with adapter as entered:
        assert entered is adapter
        assert adapter.http_client.is_closed is False
    assert adapter.http_client.is_closed is True

    error_adapter = GitHubAdapter(token="", transport=httpx2.MockTransport(handler))
    with pytest.raises(RuntimeError, match="boom"):
        async with error_adapter:
            raise RuntimeError("boom")
    assert error_adapter.http_client.is_closed is True


@pytest.mark.anyio
async def test_error_messages_do_not_expose_github_token():
    secret_token = "ghp_super_secret_token_12345"

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401, json={"message": "Bad credentials"})

    async with GitHubAdapter(
        token=secret_token, transport=httpx2.MockTransport(handler)
    ) as adapter:
        with pytest.raises(GitHubAuthError) as exc_info:
            await adapter.get_pr("owner/repo", 1)

    assert secret_token not in str(exc_info.value)
    assert secret_token not in exc_info.value.message
