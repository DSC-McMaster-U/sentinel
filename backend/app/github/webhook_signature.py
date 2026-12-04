"""Authenticate a GitHub delivery before the route processes its contents."""

import hmac
import re

from app.core.webhook import get_webhook_secret


class InvalidWebhookSignature(ValueError):
    """The signature is missing, malformed, or does not match the request body."""


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> None:
    """Return on success. Raise InvalidWebhookSignature or WebhookSecretNotConfigured on failure."""
    secret = get_webhook_secret()

    # GitHub sends the algorithm name followed by the 32-byte digest in hexadecimal.
    # Check the whole header before decoding so even trailing whitespace is rejected.
    match = re.fullmatch(r"sha256=([0-9a-fA-F]{64})", signature_header or "")
    if match is None:
        raise InvalidWebhookSignature("Invalid webhook signature.")

    # GitHub signed these exact bytes. Parsing and rebuilding JSON could change spaces
    # or Unicode escapes, giving the same event a different digest.
    expected = hmac.digest(secret, raw_body, "sha256")
    received = bytes.fromhex(match.group(1))

    # A constant-time comparison avoids revealing how many leading bytes matched.
    if not hmac.compare_digest(expected, received):
        raise InvalidWebhookSignature("Invalid webhook signature.")
