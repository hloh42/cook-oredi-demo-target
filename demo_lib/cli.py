"""Runnable CLI for the Singapore Group Bill Splitter + Receipt OCR + PayNow SGQR + WhatsApp helper."""
from __future__ import annotations

import argparse
import mimetypes
import sys
from pathlib import Path

from .pipeline import ContactInput, IngestRequest, process_ingest
from .receipt import build_even_group_split, format_group_receipt


def parse_contact(raw: str) -> tuple[str, str]:
    if ":" not in raw:
        raise argparse.ArgumentTypeError(f"Contact must be Name:Phone, got {raw!r}")
    name, phone = raw.split(":", 1)
    name, phone = name.strip(), phone.strip()
    if not name or not phone:
        raise argparse.ArgumentTypeError(f"Invalid contact: {raw!r}")
    return name, phone


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SG Group Bill Splitter with Receipt OCR, PayNow SGQR & WhatsApp links")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--subtotal", type=float, help="Pre-tax subtotal in SGD (e.g. 100.00)")
    src.add_argument("--receipt", help="Path to a receipt photo/PDF/text file to OCR")
    parser.add_argument("--provider", default=None, help="OCR provider: gemini | openai_compat | http_webhook | text")
    parser.add_argument("--paynow", required=True, help="Recipient SG mobile (e.g. 91234567)")
    parser.add_argument("--event", default=None, help="Bill reference / event name")
    parser.add_argument("--contact", action="append", type=parse_contact, required=True, help="Name:Phone (repeatable)")
    parser.add_argument("--no-service", action="store_true", help="Disable 10% service charge")
    parser.add_argument("--no-gst", action="store_true", help="Disable 9% GST")
    args = parser.parse_args(argv)

    if args.receipt:
        path = Path(args.receipt)
        blob = path.read_bytes()
        mime, _ = mimetypes.guess_type(str(path))
        req = IngestRequest(
            source="cli",
            file_bytes=blob,
            mime_type=mime or "image/jpeg",
            paynow_target=args.paynow,
            contacts=[ContactInput(name=n, phone=p) for n, p in args.contact],
            event_name=args.event,
            apply_service_charge=False if args.no_service else None,
            apply_gst=False if args.no_gst else None,
            ocr_provider=args.provider,
        )
        res = process_ingest(req)
        print(res.formatted_receipt)
        return 0

    subtotal_cents = round(args.subtotal * 100)
    total_cents, shares = build_even_group_split(
        subtotal_cents=subtotal_cents,
        contacts=args.contact,
        paynow_target=args.paynow,
        event_name=args.event or "Dinner",
        service_charge=not args.no_service,
        gst=not args.no_gst,
    )
    print(format_group_receipt(args.event or "Dinner", total_cents, shares))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
