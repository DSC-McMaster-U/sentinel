import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError
from sentinel_mcp.adapters import GitHubAdapter, GitHubAdapterError

from app.core.webhook import WebhookSecretNotConfigured
from app.github.webhook_signature import (
    InvalidWebhookSignature,
    verify_webhook_signature,
)
from app.schemas.github_webhook import PullRequestWebhook
from app.services.pull_request_intake import fetch_pull_request

router = APIRouter(tags=["webhooks"])

"https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request"

SUPPORTED_ACTIONS = {"opened", "synchronize", "reopened"}

@router.post("/webhooks/github")
async def receive_webhook(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")

    #Make sure signature matches
    try:
        verify_webhook_signature(raw_body, signature)
    except InvalidWebhookSignature:
        raise HTTPException(status_code=403, detail="Invalid Webhook") from None
    except WebhookSecretNotConfigured:
        raise HTTPException(status_code=503, detail = 'Webhook receiver is unavailable') from None

    event_type = request.headers.get("X-GitHub-Event") #X-GitHub-Even tells us what event happened (i.e. ping, PR, commit)

    if not event_type:
        raise HTTPException(
            status_code=400,
            detail="Missing GitHub event header.",
        )

    #Sentinel only cares about pull requests
    if event_type != "pull_request":
        return {
            "status": "ignored",
            "reason": "unsupported_event",
        }


    try:
        payload = json.loads(raw_body)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid JSON payload.",
        ) from None

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=422,
            detail="Webhook payload must be a JSON object.",
        )

    action = payload.get("action")

    if not isinstance(action, str) or not action:
        raise HTTPException(
            status_code=422,
            detail="Missing or invalid PR action.",
        )

    #Only check supported Actions (Double check this later:)
    '''
    Other possible actions:
    ready_for_review
    edited
    closed
    converted_to_draft
    '''

    if action not in SUPPORTED_ACTIONS:
        return {
            "status": "ignored",
            "reason": "unsupported_action",
        }

    try:
        delivery = PullRequestWebhook.model_validate(payload)
    except ValidationError:
        raise HTTPException(
            status_code=422,
            detail="Invalid pull request webhook payload.",
        ) from None


    #If everything else is valid attempt to fetch the PR.
    try:
        async with GitHubAdapter() as adapter:
            pr = await fetch_pull_request(
                adapter=adapter,
                repository=delivery.repository.full_name,
                pull_number=delivery.number,
            )
    except GitHubAdapterError:
        raise HTTPException(
            status_code=502,
            detail="GitHub pull request intake failed.",
        ) from None

    return {
        "status": "received",
        "repository": pr.repository.full_name,
        "pr_number": pr.pr_number,
    }
