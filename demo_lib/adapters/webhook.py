"""Generic API / webhook adapter (works with curl, n8n, Zapier, Make, Slack, WhatsApp Cloud API)."""
from __future__ import annotations

import base64
from typing import Any

import httpx
from pydantic import BaseModel, Field

from ..pipeline import ContactInput, IngestRequest


class GenericWebhookPayload(BaseModel):
    """Universal JSON schema so ANY external tool or workflow engine can feed receipts into the pipeline."""

    source: str = "webhook"
    reply_to: str = ""
    data_base64: str | None = None
    file_url: str | None = None
    mime_type: str | None = None
    text: str | None = None
    paynow_target: str = Field(..., min_length=4)
    paynow_target_type: str = "mobile"
    contacts: list[ContactInput] = Field(..., min_length=1)
    event_name: str | None = None
    apply_service_charge: bool | None = None
    apply_gst: bool | None = None
    ocr_provider: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def payload_to_ingest_request(
    payload: GenericWebhookPayload,
    http_client: Any | None = None,
    max_bytes: int = 10 * 1024 * 1024,
) -> IngestRequest:
    file_bytes: bytes | None = None
    mime_type = payload.mime_type

    if payload.data_base64:
        file_bytes = base64.b64decode(payload.data_base64)
        if len(file_bytes) > max_bytes:
            raise ValueError("Uploaded file exceeds 10 MB limit.")
    elif payload.file_url:
        if http_client is not None:
            r = http_client.get(payload.file_url)
        else:
            with httpx.Client(timeout=15.0, follow_redirects=True) as client:
                r = client.get(payload.file_url)
        r.raise_for_status()
        file_bytes = r.content
        if len(file_bytes) > max_bytes:
            raise ValueError("Remote file exceeds 10 MB limit.")
        if not mime_type:
            mime_type = r.headers.get("content-type", "image/jpeg").split(";")[0].strip()

    return IngestRequest(
        source=payload.source,
        reply_to=payload.reply_to,
        file_bytes=file_bytes,
        mime_type=mime_type,
        text=payload.text,
        paynow_target=payload.paynow_target,
        paynow_target_type=payload.paynow_target_type,
        contacts=payload.contacts,
        event_name=payload.event_name,
        apply_service_charge=payload.apply_service_charge,
        apply_gst=payload.apply_gst,
        ocr_provider=payload.ocr_provider,
    )
