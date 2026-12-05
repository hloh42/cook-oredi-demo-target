"""Group receipt formatting and even-split cent distribution without rounding loss."""
from __future__ import annotations

from dataclasses import dataclass

from .bill_splitter import build_whatsapp_link, calculate_sg_total
from .paynow import build_paynow_qr_payload


@dataclass(frozen=True)
class ShareItem:
    name: str
    phone: str
    cents: int
    paynow_payload: str
    whatsapp_url: str


def split_even_cents(total_cents: int, count: int) -> list[int]:
    """Split total_cents across count people so shares sum to exact total_cents."""
    if total_cents < 0:
        raise ValueError("total_cents must be non-negative")
    if count <= 0:
        raise ValueError("count must be positive")
    base, rem = divmod(total_cents, count)
    return [base + (1 if i < rem else 0) for i in range(count)]


def build_even_group_split(
    subtotal_cents: int,
    contacts: list[tuple[str, str]],
    paynow_target: str,
    event_name: str = "Dinner",
    service_charge: bool = True,
    gst: bool = True,
) -> tuple[int, list[ShareItem]]:
    """Compute SG total with tax, split evenly without losing a cent, and build PayNow + WhatsApp outputs."""
    if not contacts:
        raise ValueError("At least one contact is required")
    total_cents = calculate_sg_total(subtotal_cents, service_charge=service_charge, gst=gst)
    cent_shares = split_even_cents(total_cents, len(contacts))
    items: list[ShareItem] = []
    for (name, phone), cents in zip(contacts, cent_shares):
        sgd = f"{cents / 100:.2f}"
        payload = build_paynow_qr_payload(paynow_target, cents, reference=event_name)
        msg = f"Hi {name}, your share for {event_name} is S${sgd}. PayNow to {paynow_target} (ref: {event_name})."
        wa_url = build_whatsapp_link(phone, msg)
        items.append(
            ShareItem(
                name=name,
                phone=phone,
                cents=cents,
                paynow_payload=payload,
                whatsapp_url=wa_url,
            )
        )
    return total_cents, items


def format_group_receipt(event_name: str, total_cents: int, shares: list[ShareItem]) -> str:
    """Render a clean plain-text summary receipt for terminal or messaging."""
    lines = [
        f"=== {event_name} ===",
        f"Total (incl. SG service + GST): S${total_cents / 100:.2f}",
        "",
    ]
    for s in shares:
        lines.append(f"- {s.name}: S${s.cents / 100:.2f}")
        lines.append(f"  PayNow SGQR: {s.paynow_payload}")
        lines.append(f"  WhatsApp:    {s.whatsapp_url}")
    lines.append("")
    lines.append(f"Sum check: S${sum(s.cents for s in shares) / 100:.2f} (0c rounding loss)")
    return "\n".join(lines)


def split_proportional_cents(total_cents: int, weights: list[int]) -> list[int]:
    """Distribute total_cents proportionally across weights using largest-remainder method (0c loss)."""
    if total_cents < 0:
        raise ValueError("total_cents must be non-negative")
    if not weights or any(w < 0 for w in weights):
        raise ValueError("weights must be non-empty and non-negative")
    weight_sum = sum(weights)
    if weight_sum == 0:
        return split_even_cents(total_cents, len(weights))
    exact = [(total_cents * w) / weight_sum for w in weights]
    floors = [int(x) for x in exact]
    rem = total_cents - sum(floors)
    order = sorted(range(len(weights)), key=lambda i: (exact[i] - floors[i], -i), reverse=True)
    for idx in order[:rem]:
        floors[idx] += 1
    return floors
