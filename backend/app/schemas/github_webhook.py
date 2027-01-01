"""Fields required to identify a PR from a GitHub webhook."""

from pydantic import BaseModel, Field


class WebhookRepository(BaseModel):
    full_name: str = Field(strict=True, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",)


class PullRequestWebhook(BaseModel):
    action: str = Field(strict=True, min_length=1)
    number: int = Field(strict=True, gt=0)
    repository: WebhookRepository