"""Configuration for receiving signed GitHub webhooks."""

import os


class WebhookSecretNotConfigured(RuntimeError):
    """The backend cannot authenticate deliveries until a secret is configured."""


def get_webhook_secret() -> bytes:
    # Read at verification time so unrelated backend routes can run without a secret.
    secret = os.environ.get("GITHUB_WEBHOOK_SECRET")
    if not secret:
        raise WebhookSecretNotConfigured("GitHub webhook secret is not configured.")
    return secret.encode("utf-8")
