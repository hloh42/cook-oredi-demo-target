"""Singapore PayNow SGQR / EMVCo Merchant Presented Mode payload builder."""
from __future__ import annotations

import re
from typing import Literal

from .bill_splitter import crc16_ccitt


def tlv(tag: str, value: str) -> str:
    """Encode a single EMVCo Tag-Length-Value field."""
    if len(tag) != 2 or not tag.isdigit():
        raise ValueError(f"Invalid EMVCo tag: {tag!r}")
    if len(value) > 99:
        raise ValueError(f"Value for tag {tag} exceeds 99 characters")
    return f"{tag}{len(value):02d}{value}"


def normalize_sg_mobile(phone: str) -> str:
    """Normalize a Singapore mobile number to +65XXXXXXXX format."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 8 and digits[0] in ("8", "9"):
        return f"+65{digits}"
    if len(digits) == 10 and digits.startswith("65") and digits[2] in ("8", "9"):
        return f"+{digits}"
    raise ValueError(f"Invalid Singapore mobile number: {phone!r}")


def build_paynow_qr_payload(
    target: str,
    amount_cents: int,
    reference: str = "BillSplit",
    target_type: Literal["mobile", "uen"] = "mobile",
    editable: bool = False,
    merchant_name: str = "PayNow",
) -> str:
    """Build a spec-compliant EMVCo / SGQR PayNow payload with CRC-16/CCITT-FALSE checksum."""
    if amount_cents <= 0:
        raise ValueError("amount_cents must be positive")
    if target_type not in ("mobile", "uen"):
        raise ValueError("target_type must be 'mobile' or 'uen'")

    proxy_type = "0" if target_type == "mobile" else "2"
    proxy_val = normalize_sg_mobile(target) if target_type == "mobile" else target.strip().upper()
    if not proxy_val:
        raise ValueError("PayNow target cannot be empty")

    clean_ref = re.sub(r"[^A-Za-z0-9 _-]", "", reference).strip()[:25] or "BillSplit"
    clean_merchant = merchant_name.strip()[:25] or "PayNow"
    amount_str = f"{amount_cents / 100:.2f}"

    merchant_account_info = (
        tlv("00", "SG.PAYNOW")
        + tlv("01", proxy_type)
        + tlv("02", proxy_val)
        + tlv("03", "1" if editable else "0")
    )
    additional_data = tlv("01", clean_ref)

    body = (
        tlv("00", "01")  # Payload Format Indicator
        + tlv("01", "12")  # Dynamic QR (one-time exact amount)
        + tlv("26", merchant_account_info)
        + tlv("52", "0000")  # Merchant Category Code
        + tlv("53", "702")  # Currency: SGD (ISO 4217)
        + tlv("54", amount_str)
        + tlv("58", "SG")
        + tlv("59", clean_merchant)
        + tlv("60", "Singapore")
        + tlv("62", additional_data)
        + "6304"
    )
    return body + crc16_ccitt(body)


def verify_paynow_crc(payload: str) -> bool:
    """Verify the trailing 4-char EMVCo CRC-16/CCITT-FALSE checksum of a PayNow payload."""
    if len(payload) < 8 or "6304" not in payload[-8:-4]:
        return False
    return crc16_ccitt(payload[:-4]) == payload[-4:].upper()
