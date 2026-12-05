"""Runnable CLI for the Singapore Group Bill Splitter + PayNow SGQR + WhatsApp helper."""
from __future__ import annotations

import argparse
import sys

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
    parser = argparse.ArgumentParser(description="SG Group Bill Splitter with PayNow SGQR + WhatsApp links")
    parser.add_argument("--subtotal", type=float, required=True, help="Pre-tax subtotal in SGD (e.g. 100.00)")
    parser.add_argument("--paynow", required=True, help="Recipient SG mobile (e.g. 91234567)")
    parser.add_argument("--event", default="Dinner", help="Bill reference / event name")
    parser.add_argument("--contact", action="append", type=parse_contact, required=True, help="Name:Phone (repeatable)")
    parser.add_argument("--no-service", action="store_true", help="Disable 10% service charge")
    parser.add_argument("--no-gst", action="store_true", help="Disable 9% GST")
    args = parser.parse_args(argv)

    subtotal_cents = round(args.subtotal * 100)
    total_cents, shares = build_even_group_split(
        subtotal_cents=subtotal_cents,
        contacts=args.contact,
        paynow_target=args.paynow,
        event_name=args.event,
        service_charge=not args.no_service,
        gst=not args.no_gst,
    )
    print(format_group_receipt(args.event, total_cents, shares))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
