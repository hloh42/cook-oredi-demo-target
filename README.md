# cook-oredi-demo-target

Standalone, zero-dependency Python library & CLI for **Singapore group bill splitting**, **EMVCo / SGQR PayNow QR payload generation**, and **WhatsApp `wa.me` payment links** — also used as the live demo target repo for [Cook Oredi?](https://github.com/hloh42/justbuildlah-cookoredi).

## Quick Start (CLI)

```bash
python3 -m demo_lib.cli \
  --subtotal 100.00 \
  --paynow 91234567 \
  --event "ChiliCrab" \
  --contact "Ali:+6591111111" \
  --contact "Mei:+6592222222" \
  --contact "Raj:+6593333333"
```

## Modules
- `demo_lib/bill_splitter.py`: `calculate_sg_total` (10% service + 9% GST), `crc16_ccitt` (EMVCo CRC-16), `build_whatsapp_link`
- `demo_lib/paynow.py`: `tlv`, `normalize_sg_mobile`, `build_paynow_qr_payload` (SGQR EMVCo MPM), `verify_paynow_crc`
- `demo_lib/receipt.py`: `split_even_cents`, `build_even_group_split`, `format_group_receipt`
- `demo_lib/cli.py`: runnable CLI (`python3 -m demo_lib.cli`)
- `demo_lib/text.py`: `truncate`, `word_count`

## Ideas for Next Cook Oredi? Voice Orders
- Uneven item-by-item bill splitting (shared appetizers + individual mains)
- Promo / credit-card discount codes applied before GST
- Export group split to CSV or JSON for expense tracking
