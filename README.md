# GoDutch (`cook-oredi-demo-target`) — Receipt OCR → PayNow SGQR → WhatsApp

**Live app:** https://godutch-webapp.web.app

A standalone, export-ready **Ports-and-Adapters** Python library, CLI, and FastAPI web/webhook service for splitting Singapore group bills from any input door using any OCR API — also used as the live target repo for [Cook Oredi?](https://github.com/hloh42/justbuildlah-cookoredi).

## Architecture (Any Input Door → One Core Pipeline → Any OCR API)

```
  Input Doors (Adapters)                  OCR Providers (Pluggable)
  ──────────────────────                  ─────────────────────────
  • Web Upload UI (/)                     • gemini        (gemini-4-hydrogen, default)
  • Telegram Bot (/webhooks/telegram)     • openai_compat (OpenAI / OpenRouter / vLLM / Ollama)
  • Universal API (/api/ingest)           • http_webhook  (any custom REST OCR endpoint)
  • CLI (python3 -m demo_lib.cli)         • text          (offline deterministic fallback)
              │                                       │
              └──────────► process_ingest() ◄─────────┘
                                 │
                                 ▼
              0c-loss split -> EMVCo PayNow SGQR -> WhatsApp wa.me links
```

## 1. Run Locally (Web UI + API + Telegram Webhook)

```bash
pip install -r requirements.txt
export GEMINI_API_KEY="your-key"           # or OCR_PROVIDER=text for offline testing
uvicorn demo_lib.server:app --host 0.0.0.0 --port 8080
```
Open `http://localhost:8080` to drag-and-drop a receipt photo/PDF and get scannable PayNow QR codes + 1-tap WhatsApp links.

## 2. Run as CLI (Manual or Receipt Photo OCR)

```bash
# Quick manual split
python3 -m demo_lib.cli --subtotal 100.00 --paynow 91234567 --event "ChiliCrab" \
  --contact "Ali:+6591111111" --contact "Mei:+6592222222" --contact "Raj:+6593333333"

# Receipt photo / PDF OCR
python3 -m demo_lib.cli --receipt dinner.jpg --provider gemini --paynow 91234567 \
  --contact "Ali:+6591111111" --contact "Mei:+6592222222"
```

## 3. Connect Your Own Telegram Bot (Real Input Door)

1. Create a bot with `@BotFather` and get `TELEGRAM_BOT_TOKEN`.
2. Deploy this repo to Cloud Run (e.g., `gcloud run deploy godutch --project godutch-webapp --region asia-southeast1 --source .`) and front it with Firebase Hosting ([`firebase.json`](firebase.json) → `https://godutch-webapp.web.app`), using Secret Manager for:
   - `GEMINI_API_KEY` (or any other `OCR_PROVIDER`)
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_WEBHOOK_SECRET` (any random secret string)
   - `TELEGRAM_ALLOWED_CHAT_IDS` (optional comma-separated chat IDs)
   - `DEFAULT_PAYNOW_TARGET` & `DEFAULT_CONTACTS` (optional defaults so you can snap a receipt photo with zero caption!)
3. Register the webhook:
   ```bash
   curl -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
     -H "Content-Type: application/json" \
     -d '{"url": "https://godutch-webapp.web.app/webhooks/telegram", "secret_token": "'"${TELEGRAM_WEBHOOK_SECRET}"'"}'
   ```
4. Snap a receipt photo in Telegram (optional caption: `paynow:91234567 Ali:+6591111111 Mei:+6592222222`) → the bot replies with PayNow SGQR payloads and **1-tap WhatsApp buttons** for every friend!

## 4. Call from Any External API / n8n / Zapier / curl

```bash
curl -X POST http://localhost:8080/api/ingest \
  -H "Content-Type: application/json" \
  -d '{
    "source": "n8n",
    "data_base64": "<base64-receipt-image-or-pdf>",
    "mime_type": "image/jpeg",
    "paynow_target": "91234567",
    "contacts": [{"name": "Ali", "phone": "+6591111111"}, {"name": "Mei", "phone": "+6592222222"}]
  }'
```

## 5. Plug In Any OCR Provider

Set `OCR_PROVIDER` env var or pass `ocr_provider` per request:
- `gemini` (`GEMINI_API_KEY`) — `gemini-4-hydrogen` multimodal vision + PDF structured JSON
- `openai_compat` (`OCR_OPENAI_BASE_URL`, `OCR_OPENAI_API_KEY`, `OCR_OPENAI_MODEL`) — OpenAI, OpenRouter, Ollama, vLLM, LiteLLM
- `http_webhook` (`OCR_WEBHOOK_URL`, `OCR_WEBHOOK_API_KEY`) — any custom REST service returning `ParsedReceipt` JSON
- `text` — zero-API-key deterministic text parser
- Or call `demo_lib.register_ocr_provider("my_ocr", MyOCRClass)` in Python.

## License
Apache-2.0
