# Roadmap — Multi-Currency Fiat, FX & Traceable Agent Payments

**GoDutch** (`hloh42/cook-oredi-demo-target`, live at https://godutch-webapp.web.app) uses a **Ports-and-Adapters** architecture so new input channels, OCR models, and settlement rails can be added independently without rewriting the core 0c-loss splitter.

## Architecture Today vs. Next

| Layer | Today (Live) | Next Milestones |
|---|---|---|
| **Input Doors** | Web Upload UI, Telegram Bot Webhook, Generic REST/Webhook (`/api/ingest`), CLI | WhatsApp Cloud API webhook, email forwarding, voice-note bill capture |
| **OCR Providers** | `gemini` (`gemini-4-hydrogen`), `openai_compat`, `http_webhook`, `text` | Multi-page itemized PDF splitting, receipt confidence flags |
| **Currency & FX** | `SGD` (10% SG service charge + 9% GST) | `FXProvider` port (e.g., travel receipt in `JPY`/`THB`/`EUR` → split & settle in home currency `SGD`) |
| **Payment Rails** | Singapore **PayNow SGQR** (EMVCo MPM + CRC-16/CCITT-FALSE) + `wa.me` links | Pluggable `PaymentRail` protocol (multi-currency fiat + traceable on-chain settlement) |

---

## Phase 1 — Multi-Currency Fiat (`PaymentRail` Protocol)

All Southeast Asian QR standards share the same EMVCo Merchant Presented Mode TLV + CRC-16 foundation already implemented in `demo_lib/paynow.py`:

```python
from typing import Protocol
from pydantic import BaseModel

class PaymentInstruction(BaseModel):
    rail: str               # "paynow" | "promptpay" | "duitnow" | "epc_sepa" | "solana_pay" | "eip681"
    currency: str           # ISO 4217 ("SGD", "THB", "MYR", "EUR") or token ("USDC")
    amount_minor: int       # integer minor units (cents / micro-USDC)
    qr_payload: str         # scannable QR string or payment URI
    deep_link: str | None   # clickable payment URL if supported
    reference: str          # unique bill/share reference for reconciliation

class PaymentRail(Protocol):
    name: str
    def build(self, target: str, amount_minor: int, currency: str, reference: str) -> PaymentInstruction: ...
```

### Planned Fiat Rails
1. **Thailand — PromptPay (`THB`):** Same EMVCo TLV + CRC-16 encoder with AID `A000000677010111` and currency code `764`.
2. **Malaysia — DuitNow QR (`MYR`):** Same EMVCo TLV + CRC-16 encoder with currency code `458`.
3. **Europe — SEPA EPC QR (`EUR`):** Plain-text EPC069-12 payload for instant IBAN transfers.
4. **Global (`USD` / `GBP` / `AUD`):** Wise / PayPal.me / Stripe Payment Link adapters.
5. **Travel FX (`FXProvider`):** Parse a foreign receipt (e.g. Tokyo dinner in `JPY`), snapshot the mid-market FX rate with timestamp, and generate PayNow `SGD` shares for friends back home.

---

## Phase 2 — Traceable Crypto & Agent-in-the-Loop Purchasing (Long-Term)

Why stablecoin rails pair naturally with autonomous agents and the **Cook Oredi?** Dark Factory pattern:

1. **Deterministic Settlement Verification (No Bank Scraping):**
   - Generate **Solana Pay (`solana:...`)** or **EIP-681 (`ethereum:...` USDC on Base/Polygon)** QR URIs with a unique `reference` key per share.
   - A lightweight watcher verifies on-chain finality (`tx_hash`) and flips each friend's share (or an agent's invoice) from `pending` → `settled` automatically.
2. **Policy-Capped Autonomous Agent Purchasing (`x402` + Smart-Account Guardrails):**
   - Extend Dark Factory **Factory Rules** into verifiable on-chain spending policies (per-tx cap, daily budget limit, allowlisted vendors/domains via HTTP `402 Payment Required` / `x402`).
   - Every agent-initiated purchase produces an immutable audit trail linking `ticket_id` → `policy_version` → `tx_hash` → `eval_verdict`.

---

## Cook Oredi Ecosystem (All 3 Repos)
- **Dark Software Factory:** https://github.com/hloh42/justbuildlah-cookoredi (`Cook Oredi?` — voice/text → managed builder → independent pytest + `gemini-decision-1` → GitHub PR)
- **End-User Demo & Target App (GoDutch):** https://github.com/hloh42/cook-oredi-demo-target — live at https://godutch-webapp.web.app
- **Calibrated Grader Eval Suite (Private):** https://github.com/hloh42/cook-oredi-eval-bench (10-case / 30-criterion adversarial & calibration benchmark for `gemini-decision-1`)
