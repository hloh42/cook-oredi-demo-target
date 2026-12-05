"""Universal receipt-to-PayNow-to-WhatsApp pipeline: one contract for Web, Telegram, Webhook, and CLI."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .bill_splitter import build_whatsapp_link, calculate_sg_total
from .ocr import OCRProvider, ParsedReceipt, get_ocr_provider
from .paynow import build_paynow_qr_payload
from .receipt import ShareItem, format_group_receipt, split_even_cents


class ContactInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    phone: str = Field(..., min_length=4, max_length=30)
    custom_cents: int | None = Field(default=None, ge=0)


class IngestRequest(BaseModel):
    """Normalized input produced by ANY door (Web upload, Telegram bot, generic webhook, CLI)."""

    source: str = "api"  # e.g. "web", "telegram", "webhook", "cli"
    reply_to: str = ""
    file_bytes: bytes | None = None
    mime_type: str | None = None
    text: str | None = None
    paynow_target: str
    paynow_target_type: str = "mobile"
    contacts: list[ContactInput] = Field(..., min_length=1)
    event_name: str | None = None
    apply_service_charge: bool | None = None
    apply_gst: bool | None = None
    ocr_provider: str | None = None


class ShareOutput(BaseModel):
    name: str
    phone: str
    cents: int
    amount_sgd: str
    paynow_payload: str
    whatsapp_url: str


class IngestResult(BaseModel):
    source: str
    reply_to: str
    ocr_provider: str
    receipt: ParsedReceipt
    final_total_cents: int
    final_total_sgd: str
    shares: list[ShareOutput]
    formatted_receipt: str


def split_parsed_receipt(
    receipt: ParsedReceipt,
    contacts: list[ContactInput],
    paynow_target: str,
    paynow_target_type: str = "mobile",
    event_name: str | None = None,
    apply_service_charge: bool | None = None,
    apply_gst: bool | None = None,
    source: str = "api",
    reply_to: str = "",
    ocr_provider_name: str = "manual",
) -> IngestResult:
    """Turn a ParsedReceipt + contacts into exact 0c-loss shares, PayNow SGQR payloads, and WhatsApp links."""
    if not contacts:
        raise ValueError("At least one contact is required")

    title = (event_name or receipt.merchant or "Dinner").strip()

    # If OCR already gave a taxed total > subtotal, trust receipt.total_cents unless caller explicitly overrides tax flags
    if apply_service_charge is None and apply_gst is None and receipt.total_cents > receipt.subtotal_cents:
        final_total = receipt.total_cents
    else:
        svc = receipt.has_service_charge if apply_service_charge is None else apply_service_charge
        gst = receipt.has_gst if apply_gst is None else apply_gst
        if receipt.total_cents > receipt.subtotal_cents and svc == receipt.has_service_charge and gst == receipt.has_gst:
            final_total = receipt.total_cents
        else:
            final_total = calculate_sg_total(receipt.subtotal_cents, service_charge=svc, gst=gst)

    # Support either explicit custom_cents per contact or even cent split
    if all(c.custom_cents is not None for c in contacts):
        cent_shares = [int(c.custom_cents or 0) for c in contacts]
        final_total = sum(cent_shares)
    else:
        cent_shares = split_even_cents(final_total, len(contacts))

    share_outputs: list[ShareOutput] = []
    share_items: list[ShareItem] = []
    for c, cents in zip(contacts, cent_shares):
        if cents <= 0:
            continue
        sgd = f"{cents / 100:.2f}"
        payload = build_paynow_qr_payload(
            target=paynow_target,
            amount_cents=cents,
            reference=title,
            target_type=paynow_target_type,  # type: ignore[arg-type]
        )
        msg = f"Hi {c.name}, your share for {title} is S${sgd}. PayNow to {paynow_target} (ref: {title})."
        wa_url = build_whatsapp_link(c.phone, msg)
        share_outputs.append(
            ShareOutput(
                name=c.name,
                phone=c.phone,
                cents=cents,
                amount_sgd=sgd,
                paynow_payload=payload,
                whatsapp_url=wa_url,
            )
        )
        share_items.append(
            ShareItem(
                name=c.name,
                phone=c.phone,
                cents=cents,
                paynow_payload=payload,
                whatsapp_url=wa_url,
            )
        )

    return IngestResult(
        source=source,
        reply_to=reply_to,
        ocr_provider=ocr_provider_name,
        receipt=receipt,
        final_total_cents=final_total,
        final_total_sgd=f"{final_total / 100:.2f}",
        shares=share_outputs,
        formatted_receipt=format_group_receipt(title, final_total, share_items),
    )


def process_ingest(req: IngestRequest, provider: OCRProvider | None = None) -> IngestResult:
    """Universal entrypoint: run pluggable OCR on file/text, then generate PayNow SGQR + WhatsApp links."""
    ocr = provider if provider is not None else get_ocr_provider(req.ocr_provider)
    parsed = ocr.parse(file_bytes=req.file_bytes, mime_type=req.mime_type, hint_text=req.text)
    return split_parsed_receipt(
        receipt=parsed,
        contacts=req.contacts,
        paynow_target=req.paynow_target,
        paynow_target_type=req.paynow_target_type,
        event_name=req.event_name,
        apply_service_charge=req.apply_service_charge,
        apply_gst=req.apply_gst,
        source=req.source,
        reply_to=req.reply_to,
        ocr_provider_name=getattr(ocr, "name", type(ocr).__name__),
    )
