"""Exercise the real verifier and HTTP route with offline PR intake."""

import hmac
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from sentinel_mcp.adapters import (
    GitHubAuthError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubUpstreamError,
)

from app.api.routes import github_webhook
from app.main import app

TEST_SECRET = "endpoint-test-secret"


@pytest.fixture
def endpoint(monkeypatch):
    """Isolate configuration, retrieval, and client lifecycle from real GitHub."""
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", TEST_SECRET)
    adapter = AsyncMock()
    adapter.__aenter__.return_value = adapter
    adapter.__aexit__.return_value = False
    factory = MagicMock(return_value=adapter)
    intake = AsyncMock(return_value=SimpleNamespace(
        repository=SimpleNamespace(full_name="example/demo"), pr_number=42,
    ))
    monkeypatch.setattr(github_webhook, "GitHubAdapter", factory)
    monkeypatch.setattr(github_webhook, "fetch_pull_request", intake)
    with TestClient(app) as client:
        yield SimpleNamespace(
            client=client, adapter=adapter, factory=factory, intake=intake,
        )


def sign(body: bytes, secret: str = TEST_SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, "sha256").hexdigest()


def send(
    endpoint,
    body: bytes,
    *,
    event: str | None = "pull_request",
    signature: str | None = "auto",
):
    headers = {"Content-Type": "application/json"}
    if event is not None:
        headers["X-GitHub-Event"] = event
    if signature == "auto":
        signature = sign(body)
    if signature is not None:
        headers["X-Hub-Signature-256"] = signature
    return endpoint.client.post("/webhooks/github", content=body, headers=headers)


def payload(action="opened"):
    return {
        "action": action,
        "number": 42,
        "repository": {"full_name": "example/demo"},
        "sender": {"login": "contributor"},
    }


def assert_no_intake(endpoint):
    endpoint.factory.assert_not_called()
    endpoint.intake.assert_not_awaited()


@pytest.mark.parametrize("action", ["opened", "synchronize", "reopened"])
def test_supported_actions_fetch_pr(endpoint, action):
    response = send(endpoint, json.dumps(payload(action)).encode())
    assert response.status_code == 200
    assert response.json() == {
        "status": "received", "repository": "example/demo", "pr_number": 42,
    }
    endpoint.intake.assert_awaited_once_with(
        adapter=endpoint.adapter, repository="example/demo", pull_number=42,
    )
    endpoint.adapter.__aenter__.assert_awaited_once()
    endpoint.adapter.__aexit__.assert_awaited_once_with(None, None, None)


@pytest.mark.parametrize("signature", [
    None, "", "sha256=abc", "sha1=" + "0" * 64,
    "sha256=" + "z" * 64, "sha256=" + "0" * 64,
])
def test_bad_signatures_rejected_before_json_parsing(endpoint, signature):
    response = send(endpoint, b"not json", signature=signature)
    assert response.status_code == 403
    assert_no_intake(endpoint)


def test_body_must_match_signed_bytes(endpoint):
    body = json.dumps(payload()).encode()
    response = send(endpoint, body + b"\n", signature=sign(body))
    assert response.status_code == 403
    assert_no_intake(endpoint)


def test_wrong_signing_secret(endpoint):
    body = json.dumps(payload()).encode()
    assert send(endpoint, body, signature=sign(body, "wrong-secret")).status_code == 403
    assert_no_intake(endpoint)


@pytest.mark.parametrize("secret", [None, ""])
def test_unconfigured_secret(endpoint, monkeypatch, secret):
    if secret is None:
        monkeypatch.delenv("GITHUB_WEBHOOK_SECRET")
    else:
        monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", secret)
    assert send(endpoint, b"{}").status_code == 503
    assert_no_intake(endpoint)


@pytest.mark.parametrize("event", [None, ""])
def test_missing_event_header(endpoint, event):
    assert send(endpoint, b"{}", event=event).status_code == 400
    assert_no_intake(endpoint)


@pytest.mark.parametrize("event", ["ping", "push", "issues"])
def test_unsupported_events_ignored(endpoint, event):
    response = send(endpoint, b"{}", event=event)
    assert response.status_code == 200
    assert response.json() == {"status": "ignored", "reason": "unsupported_event"}
    assert_no_intake(endpoint)


def test_unsupported_event_still_requires_signature(endpoint):
    assert send(endpoint, b"{}", event="ping", signature=None).status_code == 403
    assert_no_intake(endpoint)


@pytest.mark.parametrize("body", [b"not json", b"{", b"\xff"])
def test_malformed_json(endpoint, body):
    assert send(endpoint, body).status_code == 400
    assert_no_intake(endpoint)


@pytest.mark.parametrize("data", [None, [], "text", 42, True])
def test_json_must_be_object(endpoint, data):
    assert send(endpoint, json.dumps(data).encode()).status_code == 422
    assert_no_intake(endpoint)


@pytest.mark.parametrize("data", [{}, {"action": None}, {"action": ""}, {"action": []}])
def test_missing_or_invalid_action(endpoint, data):
    assert send(endpoint, json.dumps(data).encode()).status_code == 422
    assert_no_intake(endpoint)


@pytest.mark.parametrize("action", ["closed", "edited", "ready_for_review"])
def test_unsupported_action_does_not_require_pr_fields(endpoint, action):
    response = send(endpoint, json.dumps({"action": action}).encode())
    assert response.status_code == 200
    assert response.json() == {"status": "ignored", "reason": "unsupported_action"}
    assert_no_intake(endpoint)


@pytest.mark.parametrize("field,value", [
    ("number", None), ("number", 0), ("number", -1), ("number", True),
    ("number", "42"), ("number", 1.5), ("repository", None),
    ("repository", {}), ("repository", {"full_name": "missing-owner"}),
    ("repository", {"full_name": "a/b/c"}),
    ("repository", {"full_name": "owner/repo with spaces"}),
])
def test_invalid_pr_identity(endpoint, field, value):
    data = payload()
    data[field] = value
    assert send(endpoint, json.dumps(data).encode()).status_code == 422
    assert_no_intake(endpoint)


@pytest.mark.parametrize("field", ["number", "repository"])
def test_missing_pr_identity(endpoint, field):
    data = payload()
    del data[field]
    assert send(endpoint, json.dumps(data).encode()).status_code == 422
    assert_no_intake(endpoint)


@pytest.mark.parametrize("error_type", [
    GitHubNotFoundError, GitHubAuthError, GitHubRateLimitError, GitHubUpstreamError,
])
def test_intake_errors_are_sanitized_and_client_closed(endpoint, error_type):
    endpoint.intake.side_effect = error_type("private upstream information")
    response = send(endpoint, json.dumps(payload()).encode())
    assert response.status_code == 502
    assert response.json() == {"detail": "GitHub pull request intake failed."}
    endpoint.adapter.__aexit__.assert_awaited_once()
    assert endpoint.adapter.__aexit__.await_args.args[0] is error_type
