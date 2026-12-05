# Friday Showcase Runbook — Connecting All 3 Repos (5–6 Min Live Demo)

Show how a **real everyday Singapore app** (**GoDutch**, `godutch-webapp.web.app`) is upgraded live by a **Dark Software Factory** (`Cook Oredi?`) backed by **empirically benchmarked calibrated evals** (`cook-oredi-eval-bench`).

---

## Pre-Flight Checklist (5 Minutes Before Showcase)

1. **Open 3 browser tabs side-by-side:**
   - **Tab 1 (The End-User App — GoDutch):** https://godutch-webapp.web.app
   - **Tab 2 (The Dark Software Factory):** https://cook-oredi-432615502002.asia-southeast1.run.app (Unlock with your `APP_PASSCODE`)
   - **Tab 3 (Live Target Repo PRs):** https://github.com/hloh42/cook-oredi-demo-target/pulls
2. **Have 1 real restaurant receipt photo** ready on your laptop/phone (or use **Sample bill** as instant backup).
3. *(Optional if you turned on `--min-instances 0` on `cook-oredi` during the week)*: Ping `https://cook-oredi-432615502002.asia-southeast1.run.app/health` 2 min beforehand to warm the container.

---

## Act 1 · The Real-World App (0:00–1:30 — Tab 1: `GoDutch`)

1. **Upload a real dinner receipt photo** (or click **Try sample**).
2. Show **`gemini-4-hydrogen` (`thinking_level: low`)** extracting every item into structured JSON.
3. **Interactive Real-Dinner Controls (0 API calls, ~20 ms):**
   - Tap individual friends on an item (e.g., *Ali* had Chili Crab, *All* shared Cereal Prawns).
   - Toggle **10% Service Charge** / **9% GST** (hawker vs. restaurant) or enter a **10% credit-card discount**.
   - Edit an item price inline if a receipt digit was smudged.
4. Show the live **0c-loss split**, scannable **PayNow SGQR** codes, **Copy QR** (`Ctrl+V` straight into WhatsApp Web!), and **Send WhatsApp** deep links.
5. **Transition line:** *"Nice utility — now what if a friend asks for a new feature while we're out to dinner and away from our IDE?"*

---

## Act 2 · The Dark Software Factory in Action (1:30–3:45 — Tab 2: `Cook Oredi?` → Tab 3: GitHub PR)

1. Point to **Factory Rules** on the right panel:
   - North Star focus, Must-Follow Rules, **Pass Bar (`80%`)**, **Auto-Retries (`1`)**, Target Repo (`hloh42/cook-oredi-demo-target`).
   - *"We set governance once — every agent loop obeys it autonomously."*
2. Switch right panel to **New Order** → hold **Order lah** (or paste one of the 3 tested Friday orders below):
   - **Order A (Multi-Currency — best crowd reaction!):**
     > *"Add a Thailand PromptPay QR builder for THB bills to the payment library using the EMVCo TLV format with AID A000000677010111, currency 764, and a verified CRC-16 checksum."*
   - **Order B (Dining Promo — super clear math):**
     > *"Add a credit-card dining discount helper that applies a percentage discount to a subtotal before 10% service charge and 9% GST, caps the discount at a maximum SGD amount, and rejects invalid percentages."*
   - **Order C (CSV Expense Export — clean & fast):**
     > *"Add a CSV export function for a completed group bill split that includes merchant, person name, exact SGD share, and PayNow payload, with proper CSV escaping."*
3. **While it cooks (~80–100 s), narrate the 4 independent verification layers & show the Refusal Proof:**
   - Click **Recorded FAIL** (in a second tab or right after) to show `gemini-decision-1` catching a skipped criterion (`95% · 91% · 11%` → refused, nothing applied!).
   - Mention our **10-case / 30-criterion adversarial benchmark** (`cook-oredi-eval-bench`):
     - **10/10 (100%)** verdict accuracy, **0 false positives**, **0.0299 Brier score**, **72-point gap** between max failing score (`22%`) and min passing score (`94%`).
     - Caught prompt injection in diffs (`8%`) & stdout (`3%`), subtle 1-cent rounding bugs (`4%`), missing test assertions (`20%`), and hardcoded reward hacks (`2%`).
4. **Live Result arrives (`Cook oredi — ready to ship`):**
   - Show the 3 green calibrated bars + peek at **Tech log** (independent `pytest` replay with stripped secrets + unified diff).
   - Click **Tapau! (Open PR)** → switch to **Tab 3 (`hloh42/cook-oredi-demo-target/pulls`)** → show the **brand-new live GitHub PR** with Auntie's probability scores & pytest proof!
   - Merge the PR on GitHub → switch back to Tab 2 and watch Cook Oredi flip to **`Completed`**.

---

## Act 3 · Roadmap & Close (3:45–5:00)

- Point to [`ROADMAP.md`](ROADMAP.md): pluggable **`PaymentRail`** protocol (PromptPay `THB`, DuitNow `MYR`, SEPA `EUR`, travel FX) + long-term traceable **USDC / x402** agent-in-the-loop settlement where Factory Rules become on-chain spending caps.
- *"Voice note in → verified GitHub PR out → real PayNow/WhatsApp app upgraded live."*
