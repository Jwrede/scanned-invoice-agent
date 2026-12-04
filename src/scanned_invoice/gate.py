"""Approval gate: decides whether an invoice is posted automatically or goes to a person.

The gate is plain code. The LLM only proposes field values; it never decides about posting.
Taken from invoice-intake-agent (same author, MIT) and extended for scans: there is no text layer to
ground the values in, so the gate can require a second, independent reading that agrees on every
critical field, and it can hold invoices where the model itself reports a field as hard to read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from . import checks
from .model import CRITICAL_FIELDS, amount, norm_id, norm_name, normalize


@dataclass
class Policy:
    non_po_limit: Decimal = Decimal("1000.00")
    po_tolerance_pct: Decimal = Decimal("0.02")
    po_tolerance_abs: Decimal = Decimal("5.00")
    currencies: tuple[str, ...] = ("EUR",)
    review_type_codes: tuple[str, ...] = ("381", "384", "389", "751")


@dataclass
class Decision:
    status: str  # "post" or "review"
    reasons: list[str] = field(default_factory=list)
    supplier_id: str | None = None

    @property
    def auto(self) -> bool:
        return self.status == "post"


def find_supplier(n: dict, suppliers: list[dict]) -> tuple[dict | None, str | None]:
    if n["seller_vat_id"]:
        same_vat = [s for s in suppliers if norm_id(s.get("vat_id")) == n["seller_vat_id"]]
        if not same_vat:
            return None, "supplier: VAT ID not in master data"
        for s in same_vat:
            if not n["seller_name"] or norm_name(s.get("name")) == n["seller_name"]:
                return s, None
        return same_vat[0], f"supplier: name differs from master data for VAT ID {n['seller_vat_id']}"
    for s in suppliers:
        if n["seller_name"] and norm_name(s.get("name")) == n["seller_name"]:
            return s, "supplier: matched by name only (no VAT ID on invoice)"
    return None, "supplier: not in master data"


def disagreements(first: dict, second: dict) -> list[str]:
    """Critical fields (and the order reference) where two readings of the same scan differ."""
    a, b = normalize(first), normalize(second)
    return [f"second reading differs: {f}" for f in CRITICAL_FIELDS + ["order_reference"] if a[f] != b[f]]


def unsure(inv: dict) -> list[str]:
    """Critical fields the model reported as hard to read."""
    named = {str(f).strip() for f in inv.get("uncertain_fields") or []}
    return [f"model reports {f} as hard to read" for f in CRITICAL_FIELDS if f in named]


def decide(inv: dict, master: dict, posted: set[tuple[str, str]] | None = None, policy: Policy | None = None,
           second: dict | None = None, use_uncertain: bool = False) -> Decision:
    """inv is the reading that would be posted. second is an independent reading of the same scan
    (another model); if given, every critical field must agree. use_uncertain holds invoices where the
    model lists a critical field in uncertain_fields."""
    policy = policy or Policy()
    posted = posted or set()
    n = normalize(inv)
    reasons = list(checks.arithmetic(inv))
    if second is not None:
        reasons += disagreements(inv, second)
    if use_uncertain:
        reasons += unsure(inv)

    supplier, why = find_supplier(n, master.get("suppliers", []))
    if why:
        reasons.append(why)
    sid = supplier["id"] if supplier else None

    if n["currency"] and n["currency"] not in policy.currencies:
        reasons.append(f"currency {n['currency']} needs review")
    if n["type_code"] in policy.review_type_codes:
        reasons.append(f"type_code {n['type_code']} (credit note, correction or self-billing) needs review")

    if supplier is not None:
        ibans = {norm_id(i) for i in supplier.get("ibans", [])}
        if n["iban"] and ibans and n["iban"] not in ibans:
            reasons.append("iban: differs from supplier master data")
        if n["invoice_number"] and (sid, n["invoice_number"]) in posted:
            reasons.append("duplicate: invoice number already posted for this supplier")

    gross = n["grand_total"]
    if n["order_reference"]:
        po = next((p for p in master.get("purchase_orders", [])
                   if norm_id(p["po_number"]) == n["order_reference"] and p.get("supplier_id") == sid), None)
        if po is None:
            reasons.append(f"order_reference {n['order_reference']}: no open purchase order for this supplier")
        elif gross is not None:
            po_gross = amount(po["gross"])
            tol = max(policy.po_tolerance_abs, abs(po_gross) * policy.po_tolerance_pct)
            if abs(gross - po_gross) > tol:
                reasons.append(f"amount {gross} deviates from purchase order {po_gross} by more than {tol}")
    elif gross is not None and abs(gross) > policy.non_po_limit:
        reasons.append(f"no purchase order and amount {gross} above limit {policy.non_po_limit}")

    return Decision("review" if reasons else "post", reasons, sid)
