"""Singapore group bill splitter, PayNow EMVCo QR helpers, and WhatsApp link builders."""
from __future__ import annotations

from urllib.parse import quote


def crc16_ccitt(payload: str) -> str:
    """Compute standard EMVCo / SGQR CRC-16/CCITT-FALSE (4 uppercase hex chars)."""
    crc = 0xFFFF
    for byte in payload.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def calculate_sg_total(subtotal_cents: int, service_charge: bool = True, gst: bool = True) -> int:
    """Return total in cents after optional 10% service charge and 9% GST (compounded)."""
    if subtotal_cents < 0:
        raise ValueError("subtotal_cents must be non-negative")
    total = float(subtotal_cents)
    if service_charge:
        total *= 1.10
    if gst:
        total *= 1.09
    return round(total)


def build_whatsapp_link(phone: str, message: str) -> str:
    """Build a wa.me click-to-send WhatsApp link with URL-encoded message."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    if not digits:
        raise ValueError("phone must contain digits")
    return f"https://wa.me/{digits}?text={quote(message, safe='')}"
