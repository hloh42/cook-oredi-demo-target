"""Pluggable OCR provider interface + built-in adapters (Gemini, OpenAI-compatible, generic HTTP, text fallback)."""
from __future__ import annotations

import base64
import json
import os
import re
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    name: str
    qty: int = 1
    amount_cents: int = Field(..., ge=0)


class ParsedReceipt(BaseModel):
    merchant: str = "Dinner"
    currency: str = "SGD"
    items: list[LineItem] = Field(default_factory=list)
    subtotal_cents: int = Field(..., ge=0)
    service_charge_cents: int = Field(default=0, ge=0)
    gst_cents: int = Field(default=0, ge=0)
    total_cents: int = Field(..., ge=0)
    has_service_charge: bool = True
    has_gst: bool = True
    raw_notes: str | None = None


OCR_SYSTEM_PROMPT = (
    "Extract receipt billing details from the uploaded image, PDF, or text into structured JSON. "
    "All monetary amounts MUST be integer cents (e.g. $12.50 -> 1250). "
    "Identify merchant name, line items, pre-tax subtotal_cents, service_charge_cents (10% in SG if present), "
    "gst_cents (9% in SG if present), and final total_cents. If service charge or GST is already included in total_cents, "
    "set has_service_charge / has_gst accordingly."
)


@runtime_checkable
class OCRProvider(Protocol):
    """Any OCR backend (Gemini, OpenAI, Azure, Textract, custom REST API, mock) implements this 1 method."""

    name: str

    def parse(
        self,
        file_bytes: bytes | None,
        mime_type: str | None,
        hint_text: str | None = None,
    ) -> ParsedReceipt: ...


class TextFallbackOCRProvider:
    """Zero-API-key deterministic parser for plain-text receipts or quick captions (e.g. 'ChiliCrab $100')."""

    name = "text"

    def parse(
        self,
        file_bytes: bytes | None,
        mime_type: str | None,
        hint_text: str | None = None,
    ) -> ParsedReceipt:
        raw = (hint_text or "").strip()
        if not raw and file_bytes and (mime_type or "").startswith("text/"):
            raw = file_bytes.decode("utf-8", errors="ignore").strip()

        amounts = re.findall(r"(?:S?\$|SGD\s*)(\d+(?:\.\d{1,2})?)", raw, flags=re.IGNORECASE)
        if not amounts:
            amounts = re.findall(r"\b(\d+\.\d{2})\b", raw)
        if not amounts:
            raise ValueError("Could not find a dollar amount in text receipt (e.g. 'ChiliCrab $100.00').")

        # Parse line items like "Chili Crab $68.00" if multiple lines, else single subtotal
        items: list[LineItem] = []
        for line in raw.splitlines():
            m = re.search(r"(.+?)\s+(?:S?\$|SGD\s*)?(\d+\.\d{2})\b", line.strip(), flags=re.IGNORECASE)
            if m:
                label = m.group(1).strip(" :-•")
                cents = round(float(m.group(2)) * 100)
                if label and label.lower() not in ("subtotal", "total", "gst", "service charge", "svc"):
                    items.append(LineItem(name=label[:60], amount_cents=cents))

        # Check explicit total vs subtotal (word boundary so "Subtotal" doesn't match "total")
        total_match = re.search(r"\btotal\s*[:=]?\s*(?:S?\$|SGD\s*)?(\d+(?:\.\d{1,2})?)", raw, flags=re.IGNORECASE)
        sub_match = re.search(r"\bsubtotal\s*[:=]?\s*(?:S?\$|SGD\s*)?(\d+(?:\.\d{1,2})?)", raw, flags=re.IGNORECASE)

        if sub_match:
            subtotal_cents = round(float(sub_match.group(1)) * 100)
        elif items:
            subtotal_cents = sum(i.amount_cents for i in items)
        else:
            subtotal_cents = round(float(amounts[-1]) * 100)

        if total_match:
            total_cents = round(float(total_match.group(1)) * 100)
            svc_cents = 0
            gst_cents = max(0, total_cents - subtotal_cents)
            has_svc = False
            has_gst = gst_cents > 0
        else:
            total_cents = subtotal_cents
            svc_cents = 0
            gst_cents = 0
            has_svc = "no svc" not in raw.lower()
            has_gst = "no gst" not in raw.lower()

        first_line = raw.splitlines()[0].strip() if raw else "Dinner"
        merchant = re.sub(r"(?:S?\$|SGD)\s*\d+(?:\.\d{1,2})?", "", first_line, flags=re.IGNORECASE).strip(" :-")[:40] or "Dinner"

        return ParsedReceipt(
            merchant=merchant,
            items=items,
            subtotal_cents=subtotal_cents,
            service_charge_cents=svc_cents,
            gst_cents=gst_cents,
            total_cents=total_cents,
            has_service_charge=has_svc,
            has_gst=has_gst,
            raw_notes="Parsed via deterministic text fallback",
        )


class OCRRateLimitError(RuntimeError):
    """Raised immediately (never sleeping) when an upstream OCR provider returns HTTP 429."""


def _extract_interaction_text(data: dict[str, Any]) -> str:
    """Extract assistant output text across SDK & REST shapes (output_text, outputs[], and 2026-05-20 steps[])."""
    if data.get("output_text"):
        return str(data["output_text"])
    parts: list[str] = []
    for o in data.get("outputs") or []:
        if o.get("type") == "text" and o.get("text"):
            parts.append(str(o["text"]))
    for step in data.get("steps") or []:
        if step.get("type") == "model_output":
            for block in step.get("content") or []:
                if block.get("type") == "text" and block.get("text"):
                    parts.append(str(block["text"]))
    raw = "".join(parts).strip()
    cleaned = re.sub(r"```(?:json)?\s*", "", raw).replace("```", "").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


class GeminiOCRProvider:
    """Multimodal receipt OCR using gemini-4-hydrogen via Interactions API (v1beta, fail-fast on 429)."""

    name = "gemini"

    def __init__(self, client: Any | None = None, model: str = "gemini-4-hydrogen", timeout_s: float = 90.0) -> None:
        self._client = client
        self.model = model
        self.timeout_s = timeout_s

    def parse(
        self,
        file_bytes: bytes | None,
        mime_type: str | None,
        hint_text: str | None = None,
    ) -> ParsedReceipt:
        blocks: list[dict[str, Any]] = []
        if file_bytes:
            clean_mime = (mime_type or "image/jpeg").split(";")[0].strip()
            block_type = "document" if clean_mime == "application/pdf" else "image"
            blocks.append(
                {
                    "type": block_type,
                    "data": base64.b64encode(file_bytes).decode("utf-8"),
                    "mime_type": clean_mime,
                }
            )
        prompt = "Parse this receipt into structured JSON with amounts in integer cents."
        if hint_text and hint_text.strip():
            prompt += f"\nUser note / caption: {hint_text.strip()}"
        blocks.append({"type": "text", "text": prompt})

        response_format = {
            "type": "text",
            "mime_type": "application/json",
            "schema": ParsedReceipt.model_json_schema(),
        }

        # Use injected SDK client (unit tests / custom client) OR fail-fast direct REST call so 429 never sleeps
        if self._client is not None:
            interaction = self._client.interactions.create(
                model=self.model,
                system_instruction=OCR_SYSTEM_PROMPT,
                input=blocks,
                response_format=response_format,
            )
            return ParsedReceipt.model_validate_json(interaction.output_text)

        import httpx

        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set.")

        with httpx.Client(timeout=self.timeout_s) as http:
            resp = http.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={
                    "x-goog-api-key": api_key,
                    "Content-Type": "application/json",
                    "Api-Revision": "2026-05-20",
                },
                json={
                    "model": self.model,
                    "system_instruction": OCR_SYSTEM_PROMPT,
                    "input": blocks,
                    "response_format": response_format,
                    "generation_config": {"thinking_level": "low"},
                },
            )

        if resp.status_code == 429:
            detail = resp.text[:240]
            try:
                detail = resp.json().get("error", {}).get("message", detail)
            except Exception:
                pass
            raise OCRRateLimitError(
                f"Gemini rate limit (429): {detail} — switch OCR Provider to 'Text Fallback', 'OpenAI-Compatible', or 'Custom HTTP', or upgrade key billing."
            )
        resp.raise_for_status()
        out_text = _extract_interaction_text(resp.json())
        return ParsedReceipt.model_validate_json(out_text)


class HTTPWebhookOCRProvider:
    """Generic REST adapter: delegate receipt OCR to ANY external HTTP endpoint (custom microservice, n8n, Azure, etc.)."""

    name = "http_webhook"

    def __init__(self, endpoint_url: str | None = None, api_key: str | None = None, http_client: Any | None = None) -> None:
        self.endpoint_url = endpoint_url or os.environ.get("OCR_WEBHOOK_URL", "")
        self.api_key = api_key or os.environ.get("OCR_WEBHOOK_API_KEY", "")
        self._http = http_client

    def parse(
        self,
        file_bytes: bytes | None,
        mime_type: str | None,
        hint_text: str | None = None,
    ) -> ParsedReceipt:
        if not self.endpoint_url:
            raise ValueError("OCR_WEBHOOK_URL must be set for http_webhook OCR provider.")
        import httpx

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "mime_type": mime_type or "image/jpeg",
            "data_base64": base64.b64encode(file_bytes).decode("utf-8") if file_bytes else None,
            "hint_text": hint_text,
        }
        if self._http is not None:
            resp = self._http.post(self.endpoint_url, headers=headers, json=payload)
        else:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(self.endpoint_url, headers=headers, json=payload)
        resp.raise_for_status()
        return ParsedReceipt.model_validate(resp.json())


class OpenAICompatibleOCRProvider:
    """Generic OpenAI-compatible Vision/Chat API adapter (works with OpenAI, OpenRouter, vLLM, Ollama, LiteLLM)."""

    name = "openai_compat"

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        http_client: Any | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("OCR_OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.api_key = api_key or os.environ.get("OCR_OPENAI_API_KEY", "")
        self.model = model or os.environ.get("OCR_OPENAI_MODEL", "gpt-4o-mini")
        self._http = http_client

    def parse(
        self,
        file_bytes: bytes | None,
        mime_type: str | None,
        hint_text: str | None = None,
    ) -> ParsedReceipt:
        import httpx

        content: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    f"{OCR_SYSTEM_PROMPT}\nReturn ONLY valid JSON matching keys: "
                    "merchant, currency, items ([{name, qty, amount_cents}]), subtotal_cents, "
                    "service_charge_cents, gst_cents, total_cents, has_service_charge, has_gst."
                    + (f"\nUser note: {hint_text}" if hint_text else "")
                ),
            }
        ]
        if file_bytes:
            clean_mime = (mime_type or "image/jpeg").split(";")[0].strip()
            b64 = base64.b64encode(file_bytes).decode("utf-8")
            content.append({"type": "image_url", "image_url": {"url": f"data:{clean_mime};base64,{b64}"}})

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": content}],
        }
        url = f"{self.base_url}/chat/completions"
        if self._http is not None:
            resp = self._http.post(url, headers=headers, json=body)
        else:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=headers, json=body)
        resp.raise_for_status()
        raw_text = resp.json()["choices"][0]["message"]["content"]
        cleaned = re.sub(r"```(?:json)?\s*", "", raw_text).replace("```", "").strip()
        return ParsedReceipt.model_validate(json.loads(cleaned))


# Pluggable registry: register your own OCRProvider at runtime without modifying demo_lib!
OCR_REGISTRY: dict[str, type] = {
    "gemini": GeminiOCRProvider,
    "http_webhook": HTTPWebhookOCRProvider,
    "openai_compat": OpenAICompatibleOCRProvider,
    "text": TextFallbackOCRProvider,
}


def register_ocr_provider(name: str, cls: type) -> None:
    OCR_REGISTRY[name.lower()] = cls


def get_ocr_provider(name: str | None = None) -> OCRProvider:
    chosen = (name or os.environ.get("OCR_PROVIDER") or ("gemini" if os.environ.get("GEMINI_API_KEY") else "text")).lower()
    if chosen not in OCR_REGISTRY:
        raise ValueError(f"Unknown OCR provider {chosen!r}. Available: {sorted(OCR_REGISTRY)}")
    return OCR_REGISTRY[chosen]()
