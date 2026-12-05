"""Telegram Bot webhook adapter: snap a receipt photo or forward a PDF -> get PayNow + 1-tap WhatsApp buttons."""
from __future__ import annotations

import hmac
import os
import re
from typing import Any

import httpx

from ..ocr import OCRProvider
from ..pipeline import ContactInput, IngestRequest, IngestResult, process_ingest


def parse_telegram_caption(
    caption: str | None,
    default_paynow: str | None = None,
    default_contacts_raw: str | None = None,
) -> tuple[str, list[ContactInput], str | None, str]:
    """Extract optional `paynow:91234567`, `event:ChiliCrab`, and `Name:+6591111111` pairs from a Telegram caption."""
    text = (caption or "").strip()
    paynow = default_paynow or os.environ.get("DEFAULT_PAYNOW_TARGET", "91234567")
    event_name: str | None = None

    m_pn = re.search(r"paynow\s*:\s*([+\w-]+)", text, flags=re.IGNORECASE)
    if m_pn:
        paynow = m_pn.group(1)

    m_ev = re.search(r"event\s*:\s*([A-Za-z0-9_-]+)", text, flags=re.IGNORECASE)
    if m_ev:
        event_name = m_ev.group(1)

    contacts: list[ContactInput] = []
    for m in re.finditer(r"([A-Za-z][A-Za-z0-9_-]{0,30})\s*:\s*(\+?\d[\d-]{6,15})", text):
        label, phone = m.group(1), m.group(2)
        if label.lower() in ("paynow", "event"):
            continue
        contacts.append(ContactInput(name=label, phone=phone))

    if not contacts:
        raw_defaults = default_contacts_raw or os.environ.get(
            "DEFAULT_CONTACTS",
            "Friend1:+6591111111,Friend2:+6592222222",
        )
        for pair in raw_defaults.split(","):
            if ":" in pair:
                name, phone = pair.split(":", 1)
                if name.strip() and phone.strip():
                    contacts.append(ContactInput(name=name.strip(), phone=phone.strip()))

    return paynow, contacts, event_name, text


class TelegramAdapter:
    """Connects Telegram Bot API webhooks to the universal `process_ingest` pipeline."""

    def __init__(
        self,
        bot_token: str | None = None,
        webhook_secret: str | None = None,
        allowed_chat_ids: set[str] | None = None,
        http_client: Any | None = None,
    ) -> None:
        self.bot_token = bot_token if bot_token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.webhook_secret = webhook_secret if webhook_secret is not None else os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
        if allowed_chat_ids is not None:
            self.allowed_chat_ids = allowed_chat_ids
        else:
            raw = os.environ.get("TELEGRAM_ALLOWED_CHAT_IDS", "").strip()
            self.allowed_chat_ids = {x.strip() for x in raw.split(",") if x.strip()} if raw else set()
        self._http = http_client

    def verify_secret(self, header_value: str | None) -> bool:
        if not self.webhook_secret:
            return True
        if not header_value:
            return False
        return hmac.compare_digest(header_value, self.webhook_secret)

    def _download_telegram_file(self, file_id: str) -> tuple[bytes, str]:
        if not self.bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN is required to download Telegram media.")
        api_base = f"https://api.telegram.org/bot{self.bot_token}"
        file_base = f"https://api.telegram.org/file/bot{self.bot_token}"

        def _fetch(client: Any) -> tuple[bytes, str]:
            meta = client.get(f"{api_base}/getFile", params={"file_id": file_id})
            meta.raise_for_status()
            file_path = meta.json()["result"]["file_path"]
            blob = client.get(f"{file_base}/{file_path}")
            blob.raise_for_status()
            lower = file_path.lower()
            if lower.endswith(".png"):
                mime = "image/png"
            elif lower.endswith(".pdf"):
                mime = "application/pdf"
            elif lower.endswith(".webp"):
                mime = "image/webp"
            else:
                mime = "image/jpeg"
            return blob.content, mime

        if self._http is not None:
            return _fetch(self._http)
        with httpx.Client(timeout=20.0) as client:
            return _fetch(client)

    def send_result_message(self, chat_id: int | str, result: IngestResult) -> dict[str, Any]:
        """Send formatted split summary + inline 1-tap WhatsApp URL buttons back to Telegram."""
        if not self.bot_token:
            return {"ok": False, "skipped": "no bot token"}

        lines = [
            f"*{result.receipt.merchant}* — Total: S${result.final_total_sgd}",
            "",
        ]
        buttons = []
        for s in result.shares:
            lines.append(f"• {s.name}: S${s.amount_sgd}")
            lines.append(f"  `{s.paynow_payload}`")
            buttons.append([{"text": f"WhatsApp {s.name} (S${s.amount_sgd})", "url": s.whatsapp_url}])

        payload = {
            "chat_id": chat_id,
            "text": "\n".join(lines),
            "parse_mode": "Markdown",
            "reply_markup": {"inline_keyboard": buttons},
        }
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        if self._http is not None:
            r = self._http.post(url, json=payload)
            return r.json()
        with httpx.Client(timeout=15.0) as client:
            r = client.post(url, json=payload)
            return r.json()

    def handle_update(
        self,
        update: dict[str, Any],
        ocr_provider: OCRProvider | None = None,
        send_reply: bool = True,
    ) -> dict[str, Any]:
        """Parse a Telegram update (photo, document, or text) and run the universal receipt pipeline."""
        message = update.get("message") or update.get("edited_message")
        if not message:
            return {"ok": True, "ignored": "no message"}

        chat_id = str(message.get("chat", {}).get("id", ""))
        if self.allowed_chat_ids and chat_id not in self.allowed_chat_ids:
            return {"ok": False, "rejected": "chat_id not in TELEGRAM_ALLOWED_CHAT_IDS"}

        caption_or_text = message.get("caption") or message.get("text") or ""
        paynow, contacts, event_name, hint_text = parse_telegram_caption(caption_or_text)

        file_bytes: bytes | None = None
        mime_type: str | None = None

        photos = message.get("photo")
        document = message.get("document")
        if photos:
            # Largest resolution is the last element in Telegram's photo array
            file_bytes, mime_type = self._download_telegram_file(photos[-1]["file_id"])
        elif document:
            file_bytes, mime_type = self._download_telegram_file(document["file_id"])
            if document.get("mime_type"):
                mime_type = document["mime_type"]
        elif not hint_text:
            return {"ok": True, "ignored": "empty message"}

        req = IngestRequest(
            source="telegram",
            reply_to=chat_id,
            file_bytes=file_bytes,
            mime_type=mime_type,
            text=hint_text or None,
            paynow_target=paynow,
            contacts=contacts,
            event_name=event_name,
        )
        result = process_ingest(req, provider=ocr_provider)

        telegram_resp = None
        if send_reply and self.bot_token and chat_id:
            telegram_resp = self.send_result_message(chat_id, result)

        return {
            "ok": True,
            "result": result.model_dump(),
            "telegram_reply": telegram_resp,
        }
