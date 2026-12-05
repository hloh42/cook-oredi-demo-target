"""FastAPI server exposing Web UI, Generic API/Webhook, OCR-only, Split, and Telegram Bot webhook doors."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .adapters.telegram import TelegramAdapter
from .adapters.webhook import GenericWebhookPayload, payload_to_ingest_request
from .ocr import OCR_REGISTRY, OCRRateLimitError, ParsedReceipt, TextFallbackOCRProvider, get_ocr_provider
from .pipeline import ContactInput, IngestRequest, IngestResult, process_ingest, split_parsed_receipt

load_dotenv()

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

app = FastAPI(title="SG Bill Splitter — Receipt OCR to PayNow & WhatsApp", version="0.2.0")


def _active_ocr_provider(name: str | None = None):
    return get_ocr_provider(name)


def _telegram_adapter() -> TelegramAdapter:
    return TelegramAdapter()


class SplitBody(BaseModel):
    receipt: ParsedReceipt
    contacts: list[ContactInput] = Field(..., min_length=1)
    paynow_target: str = Field(..., min_length=4)
    paynow_target_type: str = "mobile"
    event_name: str | None = None
    apply_service_charge: bool | None = None
    apply_gst: bool | None = None


@app.get("/health")
def health() -> dict[str, Any]:
    provider = os.environ.get("OCR_PROVIDER") or ("gemini" if os.environ.get("GEMINI_API_KEY") else "text")
    return {
        "ok": True,
        "ocr_provider": provider,
        "available_ocr_providers": sorted(OCR_REGISTRY.keys()),
        "input_doors": ["web_upload", "api_ingest_json", "api_ingest_multipart", "telegram_webhook", "cli"],
    }


@app.get("/api/providers")
def list_providers() -> dict[str, Any]:
    return health()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


@app.post("/api/ocr", response_model=ParsedReceipt)
async def ocr_only(
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    provider: str | None = Form(default=None),
) -> ParsedReceipt:
    """Step 1 standalone: upload a receipt image/PDF (or paste text) -> structured ParsedReceipt JSON."""
    file_bytes: bytes | None = None
    mime_type: str | None = None
    if file is not None:
        file_bytes = await file.read()
        if len(file_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Receipt file too large (max 10 MB).")
        mime_type = file.content_type or "image/jpeg"

    if not file_bytes and not (text and text.strip()):
        raise HTTPException(status_code=400, detail="Upload a receipt image/PDF or provide receipt text.")

    try:
        ocr = _active_ocr_provider(provider)
        return await asyncio.to_thread(ocr.parse, file_bytes, mime_type, text)
    except OCRRateLimitError as exc:
        if not file_bytes and text and text.strip():
            return TextFallbackOCRProvider().parse(None, None, text)
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"OCR provider error: {type(exc).__name__}: {exc}") from exc


@app.post("/api/split", response_model=IngestResult)
def split_from_receipt(body: SplitBody) -> IngestResult:
    """Step 2 standalone: take reviewed/edited ParsedReceipt + contacts -> PayNow SGQR + WhatsApp links."""
    try:
        return split_parsed_receipt(
            receipt=body.receipt,
            contacts=body.contacts,
            paynow_target=body.paynow_target,
            paynow_target_type=body.paynow_target_type,
            event_name=body.event_name,
            apply_service_charge=body.apply_service_charge,
            apply_gst=body.apply_gst,
            source="web",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/ingest", response_model=IngestResult)
async def universal_ingest(request: Request) -> IngestResult:
    """Universal intake door: accepts EITHER JSON/base64 (`GenericWebhookPayload`) OR `multipart/form-data`."""
    content_type = request.headers.get("content-type", "")

    try:
        if "application/json" in content_type:
            raw = await request.json()
            payload = GenericWebhookPayload.model_validate(raw)
            req = await asyncio.to_thread(payload_to_ingest_request, payload)
        else:
            form = await request.form()
            upload = form.get("file")
            file_bytes: bytes | None = None
            mime_type: str | None = None
            if upload is not None and hasattr(upload, "read"):
                file_bytes = await upload.read()
                if len(file_bytes) > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Receipt file too large (max 10 MB).")
                mime_type = getattr(upload, "content_type", None) or "image/jpeg"

            contacts_raw = str(form.get("contacts") or "[]")
            contacts = [ContactInput.model_validate(c) for c in json.loads(contacts_raw)]
            req = IngestRequest(
                source=str(form.get("source") or "web"),
                reply_to=str(form.get("reply_to") or ""),
                file_bytes=file_bytes,
                mime_type=mime_type,
                text=str(form.get("text")) if form.get("text") else None,
                paynow_target=str(form.get("paynow_target") or ""),
                paynow_target_type=str(form.get("paynow_target_type") or "mobile"),
                contacts=contacts,
                event_name=str(form.get("event_name")) if form.get("event_name") else None,
                ocr_provider=str(form.get("ocr_provider")) if form.get("ocr_provider") else None,
            )

        ocr = _active_ocr_provider(req.ocr_provider)
        try:
            return await asyncio.to_thread(process_ingest, req, ocr)
        except OCRRateLimitError as exc:
            # Graceful auto-fallback if text was supplied (zero user breakage when Gemini RPD is exhausted)
            if not req.file_bytes and req.text and req.text.strip():
                res = await asyncio.to_thread(process_ingest, req, TextFallbackOCRProvider())
                res.ocr_provider = "text (auto-fallback: gemini 429)"
                return res
            raise HTTPException(status_code=429, detail=str(exc)) from exc
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Ingest error: {type(exc).__name__}: {exc}") from exc


@app.post("/webhooks/telegram")
async def telegram_webhook(
    request: Request,
    x_telegram_secret: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict[str, Any]:
    """Real Telegram Bot webhook door: photo/PDF/text -> universal pipeline -> inline WhatsApp buttons."""
    adapter = _telegram_adapter()
    if not adapter.verify_secret(x_telegram_secret):
        raise HTTPException(status_code=401, detail="Invalid Telegram webhook secret token.")

    update = await request.json()
    try:
        ocr = _active_ocr_provider()
        return await asyncio.to_thread(adapter.handle_update, update, ocr, True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Telegram handler failed: {type(exc).__name__}: {exc}") from exc
