"""Unit tests for pluggable OCR providers and the universal receipt pipeline (all network calls mocked)."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from demo_lib.cli import main as cli_main
from demo_lib.ocr import (
    GeminiOCRProvider,
    HTTPWebhookOCRProvider,
    OpenAICompatibleOCRProvider,
    ParsedReceipt,
    TextFallbackOCRProvider,
    get_ocr_provider,
    register_ocr_provider,
)
from demo_lib.paynow import verify_paynow_crc
from demo_lib.pipeline import ContactInput, IngestRequest, process_ingest


def test_text_fallback_ocr_parses_multiline_receipt():
    ocr = TextFallbackOCRProvider()
    parsed = ocr.parse(None, None, "Jumbo Seafood\nChili Crab $68.00\nCereal Prawns $32.00")
    assert parsed.merchant == "Jumbo Seafood"
    assert parsed.subtotal_cents == 10000
    assert len(parsed.items) == 2


def test_gemini_ocr_provider_sends_image_and_pdf_blocks():
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=(
            '{"merchant": "Newton Hawker", "currency": "SGD", '
            '"items": [{"name": "Satay", "qty": 1, "amount_cents": 5000}], '
            '"subtotal_cents": 5000, "service_charge_cents": 0, "gst_cents": 0, '
            '"total_cents": 5000, "has_service_charge": false, "has_gst": false}'
        )
    )
    provider = GeminiOCRProvider(client=mock_client)

    res_img = provider.parse(b"FAKE_JPG", "image/jpeg", "Dinner")
    assert res_img.merchant == "Newton Hawker"
    assert res_img.total_cents == 5000
    kwargs = mock_client.interactions.create.call_args.kwargs
    assert kwargs["model"] == "gemini-4-hydrogen"
    assert any(b.get("type") == "image" and b.get("mime_type") == "image/jpeg" for b in kwargs["input"])

    provider.parse(b"FAKE_PDF", "application/pdf")
    kwargs_pdf = mock_client.interactions.create.call_args.kwargs
    assert any(b.get("type") == "document" and b.get("mime_type") == "application/pdf" for b in kwargs_pdf["input"])


def test_http_webhook_ocr_provider_delegates_to_any_rest_api():
    fake_http = MagicMock()
    fake_resp = MagicMock()
    fake_resp.json.return_value = {
        "merchant": "Custom OCR API",
        "subtotal_cents": 8000,
        "total_cents": 8000,
        "has_service_charge": True,
        "has_gst": True,
    }
    fake_http.post.return_value = fake_resp

    provider = HTTPWebhookOCRProvider(endpoint_url="https://ocr.example.com/parse", api_key="tok", http_client=fake_http)
    parsed = provider.parse(b"IMG_BYTES", "image/png", "test")
    assert parsed.merchant == "Custom OCR API"
    assert fake_http.post.call_args.kwargs["headers"]["Authorization"] == "Bearer tok"


def test_openai_compatible_ocr_provider_works_with_any_compatible_endpoint():
    fake_http = MagicMock()
    fake_resp = MagicMock()
    fake_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": '{"merchant": "OpenAI Vision", "subtotal_cents": 10000, "total_cents": 11990, "has_service_charge": true, "has_gst": true}'
                }
            }
        ]
    }
    fake_http.post.return_value = fake_resp

    provider = OpenAICompatibleOCRProvider(base_url="https://openrouter.ai/api/v1", api_key="k", model="vision-x", http_client=fake_http)
    parsed = provider.parse(b"PNG", "image/png")
    assert parsed.merchant == "OpenAI Vision"
    assert parsed.total_cents == 11990


def test_register_custom_ocr_provider_and_process_ingest():
    class DummyProvider:
        name = "dummy_custom"

        def parse(self, file_bytes, mime_type, hint_text=None):
            return ParsedReceipt(merchant="Kopitiam", subtotal_cents=10000, total_cents=10000)

    register_ocr_provider("dummy_custom", DummyProvider)
    p = get_ocr_provider("dummy_custom")

    req = IngestRequest(
        source="custom_door",
        reply_to="room-42",
        text="Dinner",
        paynow_target="91234567",
        contacts=[
            ContactInput(name="Ali", phone="+6591111111"),
            ContactInput(name="Mei", phone="+6592222222"),
            ContactInput(name="Raj", phone="+6593333333"),
        ],
    )
    res = process_ingest(req, provider=p)
    assert res.final_total_cents == 11990
    assert sum(s.cents for s in res.shares) == 11990
    assert all(verify_paynow_crc(s.paynow_payload) for s in res.shares)
    assert all(s.whatsapp_url.startswith("https://wa.me/65") for s in res.shares)


def test_cli_supports_receipt_file_upload(tmp_path, capsys):
    f = tmp_path / "receipt.txt"
    f.write_text("Din Tai Fung\nXiao Long Bao $100.00\n", encoding="utf-8")
    code = cli_main([
        "--receipt", str(f),
        "--provider", "text",
        "--paynow", "91234567",
        "--contact", "Ali:+6591111111",
        "--contact", "Mei:+6592222222",
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert "Din Tai Fung" in out
    assert "S$119.90" in out
    assert "SG.PAYNOW" in out


def test_extract_interaction_text_handles_2026_05_20_steps_format():
    from demo_lib.ocr import _extract_interaction_text

    payload = {
        "status": "completed",
        "service_tier": "standard",
        "steps": [
            {"type": "thought", "signature": "abc"},
            {
                "type": "model_output",
                "content": [
                    {
                        "type": "text",
                        "text": '{"merchant":"Din Tai Fung","subtotal_cents":10000,"total_cents":11990}',
                    }
                ],
            },
        ],
    }
    parsed = ParsedReceipt.model_validate_json(_extract_interaction_text(payload))
    assert parsed.merchant == "Din Tai Fung"
    assert parsed.total_cents == 11990
