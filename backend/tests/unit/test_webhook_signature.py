"""Exercise the verifier without running a server or using GitHub credentials."""

import hmac

import pytest

from app.core.webhook import WebhookSecretNotConfigured
from app.github.webhook_signature import (
    InvalidWebhookSignature,
    verify_webhook_signature,
)

TEST_SECRET = "local-test-secret"
BODY = b'{"action": "opened", "number": 42}\n'


def sign(body: bytes, secret: str = TEST_SECRET) -> str:
    """Play the sender in tests by attaching the header GitHub would send."""
    return "sha256=" + hmac.new(secret.encode(), body, "sha256").hexdigest()


@pytest.fixture(autouse=True)
def configure_test_secret(monkeypatch):
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", TEST_SECRET)


def test_accepts_valid_signature():
    verify_webhook_signature(BODY, sign(BODY))


def test_github_published_example(monkeypatch):
    # GitHub's public example checks our implementation against an independent result.
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "It's a Secret to Everybody")
    signature = (
        "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"
    )
    verify_webhook_signature(b"Hello, World!", signature)


def test_rejects_wrong_secret():
    with pytest.raises(InvalidWebhookSignature):
        verify_webhook_signature(BODY, sign(BODY, "different-test-secret"))


def test_rejects_changed_body():
    # Removing just the newline preserves the JSON meaning but changes the signed bytes.
    with pytest.raises(InvalidWebhookSignature):
        verify_webhook_signature(BODY.rstrip(), sign(BODY))


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "sha1=" + "0" * 64,
        "sha256=abc",
        "sha256=" + "0" * 65,
        "sha256=" + "z" * 64,
        sign(BODY) + "\n",
    ],
)
def test_rejects_missing_or_malformed_header(header):
    with pytest.raises(InvalidWebhookSignature):
        verify_webhook_signature(BODY, header)


@pytest.mark.parametrize("secret", [None, ""])
def test_requires_configured_secret(monkeypatch, secret):
    if secret is None:
        monkeypatch.delenv("GITHUB_WEBHOOK_SECRET")
    else:
        monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", secret)

    # Even a signature computed with an empty key must fail when setup is incomplete.
    with pytest.raises(WebhookSecretNotConfigured):
        verify_webhook_signature(BODY, sign(BODY, ""))
