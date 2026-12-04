"""Normalized invoice data, keyed by EN 16931 business terms (BT numbers in comments).

Taken from invoice-intake-agent (same author, MIT)."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

# Header fields compared in the measurement. Order is the report order.
HEADER_FIELDS = [
    "invoice_number",  # BT-1
    "issue_date",  # BT-2
    "type_code",  # BT-3
    "currency",  # BT-5
    "seller_name",  # BT-27
    "seller_vat_id",  # BT-31
    "buyer_name",  # BT-44
    "order_reference",  # BT-13
    "due_date",  # BT-9
    "iban",  # BT-84 (first payment account)
    "line_total",  # BT-106
    "allowance_total",  # BT-107
    "charge_total",  # BT-108
    "tax_basis_total",  # BT-109
    "tax_total",  # BT-110
    "grand_total",  # BT-112
    "prepaid_total",  # BT-113
    "due_payable",  # BT-115
]

AMOUNT_FIELDS = {
    "line_total",
    "allowance_total",
    "charge_total",
    "tax_basis_total",
    "tax_total",
    "grand_total",
    "prepaid_total",
    "due_payable",
}
DATE_FIELDS = {"issue_date", "due_date"}
ID_FIELDS = {"invoice_number", "seller_vat_id", "iban", "order_reference", "type_code", "currency"}
NAME_FIELDS = {"seller_name", "buyer_name"}

# A wrong value in one of these fields changes what is paid, to whom, or how it is booked.
CRITICAL_FIELDS = [
    "invoice_number",
    "issue_date",
    "type_code",
    "currency",
    "seller_vat_id",
    "iban",
    "tax_basis_total",
    "tax_total",
    "grand_total",
    "due_payable",
]


def amount(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).strip()).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def norm_id(value) -> str | None:
    if value is None:
        return None
    s = re.sub(r"\s+", "", str(value)).upper()
    return s or None


_NAME_NOISE = {"herr", "herrn", "frau", "mr", "mrs", "ms", "gmbh", "ag", "kg", "ohg", "ug", "sarl", "sas", "sa",
               "ltd", "limited", "inc", "co", "se", "eg", "ev"}


def norm_name(value) -> str | None:
    """Case, punctuation, salutation and legal form do not count as a different party."""
    if value is None:
        return None
    words = re.sub(r"[^\w]+", " ", str(value).casefold()).split()
    s = " ".join(w for w in words if w not in _NAME_NOISE)
    return s or None


def norm_date(value) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s)
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}"
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2}).*", s)
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}"
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)
    if m:
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    return s or None


def normalize(inv: dict) -> dict:
    """Return a copy with every field in comparable form. Missing fields become None."""
    out: dict = {}
    for f in HEADER_FIELDS:
        v = inv.get(f)
        if f in AMOUNT_FIELDS:
            out[f] = amount(v)
        elif f in DATE_FIELDS:
            out[f] = norm_date(v)
        elif f in ID_FIELDS:
            out[f] = norm_id(v)
        else:
            out[f] = norm_name(v)
    lines = []
    for ln in inv.get("lines") or []:
        lines.append(
            {
                "name": norm_name(ln.get("name")),
                "quantity": amount(ln.get("quantity")),
                "net_amount": amount(ln.get("net_amount")),
            }
        )
    out["lines"] = lines
    return out


def to_jsonable(inv: dict) -> dict:
    """Decimals to strings, for JSON files and Postgres jsonb."""

    def conv(v):
        if isinstance(v, Decimal):
            return str(v)
        if isinstance(v, list):
            return [conv(x) for x in v]
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items()}
        return v

    return conv(inv)
