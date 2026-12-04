from fastapi import APIRouter, HTTPException, Request

from app.core.webhook import WebhookSecretNotConfigured

from app.github.webhook_signature import(InvalidWebhookSignature, verify_webhook_signature)

router = APIRouter(tags=["webhooks"])

@router.post("/webhooks/github")
async def receive_webhook(request: Request):
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")

