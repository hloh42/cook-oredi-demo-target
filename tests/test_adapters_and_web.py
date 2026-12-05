"""Unit tests for FastAPI Web UI, Generic API/Webhook ingest, and Telegram Bot webhook adapter."""
import base64
import json
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from demo_lib.adapters.telegram import TelegramAdapter, parse_telegram_caption
from demo_lib.ocr import ParsedReceipt, TextFallbackOCRProvider
from demo_lib.paynow import verify_paynow_crc
from demo_lib.server import app

client = TestClient(app)


def test_web_ui_and_health_endpoints():
    r_h = client.get("/health")
    assert r_h.status_code == 200
    assert r_h.json()["ok"] is True
    assert "telegram_webhook" in r_h.json()["input_doors"]

    r_i = client.get("/")
    assert r_i.status_code == 200
    assert "SG Bill Splitter" in r_i.text


def test_generic_json_webhook_ingest():
    payload = {
        "source": "n8n_workflow",
        "reply_to": "slack-channel-1",
        "text": "Chili Crab\nTotal: $119.90",
        "paynow_target": "91234567",
        "contacts": [
            {"name": "Ali", "phone": "+6591111111"},
            {"name": "Mei", "phone": "+6592222222"},
            {"name": "Raj", "phone": "+6593333333"},
        ],
        "ocr_provider": "text",
    }
    r = client.post("/api/ingest", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "n8n_workflow"
    assert body["final_total_cents"] == 11990
    assert [s["cents"] for s in body["shares"]] == [3997, 3997, 3996]
    assert all(verify_paynow_crc(s["paynow_payload"]) for s in body["shares"])


def test_multipart_file_upload_ingest_and_ocr_then_split():
    # Multipart file upload directly to /api/ingest
    receipt_txt = b"Satay Club\nSubtotal $100.00\n"
    r = client.post(
        "/api/ingest",
        files={"file": ("receipt.txt", receipt_txt, "text/plain")},
        data={
            "source": "web",
            "paynow_target": "91234567",
            "ocr_provider": "text",
            "contacts": json.dumps([
                {"name": "Ali", "phone": "+6591111111"},
                {"name": "Mei", "phone": "+6592222222"},
            ]),
        },
    )
    assert r.status_code == 200
    assert r.json()["final_total_cents"] == 11990

    # Two-step: /api/ocr -> /api/split
    r_ocr = client.post(
        "/api/ocr",
        data={"text": "Kopi Shop\nKopi $10.00\nToast $10.00", "provider": "text"},
    )
    assert r_ocr.status_code == 200
    parsed = r_ocr.json()
    assert parsed["subtotal_cents"] == 2000

    r_split = client.post(
        "/api/split",
        json={
            "receipt": parsed,
            "paynow_target": "91234567",
            "contacts": [{"name": "Ali", "phone": "+6591111111"}],
            "apply_service_charge": False,
            "apply_gst": False,
        },
    )
    assert r_split.status_code == 200
    assert r_split.json()["final_total_cents"] == 2000


def test_telegram_webhook_rejects_forged_secret_and_processes_photo(monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "super-secret-tg")

    # Forged request without secret -> 401
    r_401 = client.post("/webhooks/telegram", json={"message": {"chat": {"id": 1}, "text": "hi"}})
    assert r_401.status_code == 401

    # Valid Telegram photo update -> downloads photo, runs OCR, replies with inline WhatsApp buttons
    fake_http = MagicMock()
    meta_resp = MagicMock()
    meta_resp.json.return_value = {"ok": True, "result": {"file_path": "photos/receipt.jpg"}}
    blob_resp = MagicMock()
    blob_resp.content = b"FAKE_JPEG_BYTES"
    send_resp = MagicMock()
    send_resp.json.return_value = {"ok": True, "result": {"message_id": 99}}
    fake_http.get.side_effect = [meta_resp, blob_resp]
    fake_http.post.return_value = send_resp

    class FakeVisionOCR:
        name = "fake_vision"

        def parse(self, file_bytes, mime_type, hint_text=None):
            assert file_bytes == b"FAKE_JPEG_BYTES"
            assert mime_type == "image/jpeg"
            return ParsedReceipt(merchant="Lau Pa Sat", subtotal_cents=10000, total_cents=11990)

    adapter = TelegramAdapter(bot_token="123:ABC", webhook_secret="super-secret-tg", http_client=fake_http)
    monkeypatch.setattr("demo_lib.server._telegram_adapter", lambda: adapter)
    monkeypatch.setattr("demo_lib.server._active_ocr_provider", lambda name=None: FakeVisionOCR())

    update = {
        "message": {
            "chat": {"id": 777},
            "caption": "paynow:91234567 Ali:+6591111111 Mei:+6592222222",
            "photo": [{"file_id": "small_id"}, {"file_id": "large_id"}],
        }
    }
    r_ok = client.post(
        "/webhooks/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": "super-secret-tg"},
        json=update,
    )
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["ok"] is True
    assert data["result"]["receipt"]["merchant"] == "Lau Pa Sat"
    assert data["result"]["final_total_cents"] == 11990

    # Confirm Telegram reply included inline keyboard URL buttons for WhatsApp
    sent_payload = fake_http.post.call_args.kwargs["json"]
    assert sent_payload["chat_id"] == "777"
    kb = sent_payload["reply_markup"]["inline_keyboard"]
    assert len(kb) == 2
    assert kb[0][0]["url"].startswith("https://wa.me/6591111111")


def test_parse_telegram_caption_helper():
    pn, contacts, ev, _ = parse_telegram_caption("paynow:88887777 event:Supper Ali:+6591111111 Mei:92222222")
    assert pn == "88887777"
    assert ev == "Supper"
    assert [c.name for c in contacts] == ["Ali", "Mei"]


def test_ingest_handles_gemini_429_fast_with_text_fallback_and_429_on_image(monkeypatch):
    from demo_lib.ocr import OCRRateLimitError

    class RateLimitedOCR:
        name = "gemini"

        def parse(self, file_bytes, mime_type, hint_text=None):
            raise OCRRateLimitError("Rate limit exceeded (429)")

    monkeypatch.setattr("demo_lib.server._active_ocr_provider", lambda name=None: RateLimitedOCR())

    # Text input gracefully auto-falls back to deterministic text OCR (200 OK!)
    r_text = client.post(
        "/api/ingest",
        data={
            "source": "web",
            "paynow_target": "91234567",
            "text": "Jumbo Seafood\nChili Crab $100.00",
            "contacts": json.dumps([{"name": "Ali", "phone": "+6591111111"}]),
        },
    )
    assert r_text.status_code == 200
    assert "auto-fallback" in r_text.json()["ocr_provider"]
    assert r_text.json()["final_total_cents"] == 11990

    # Image upload returns immediate 429 instead of hanging for 300s!
    r_img = client.post(
        "/api/ingest",
        files={"file": ("r.jpg", b"JPG", "image/jpeg")},
        data={
            "source": "web",
            "paynow_target": "91234567",
            "contacts": json.dumps([{"name": "Ali", "phone": "+6591111111"}]),
        },
    )
    assert r_img.status_code == 429
    assert "429" in r_img.json()["detail"]
