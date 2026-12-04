"""Deterministic checks on an invoice record. Each failed check becomes a review reason.

Arithmetic rules follow the EN 16931 business rules BR-CO-10, BR-CO-13, BR-CO-15 and BR-CO-16.
A scanned invoice has no text layer, so the text grounding check of invoice-intake-agent does not apply
here; its role is taken by the second reading in gate.py.
"""

from __future__ import annotations

import re
from decimal import Decimal

from .model import normalize

TOL = Decimal("0.01")


def _eq(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOL


def iban_valid(iban: str) -> bool:
    s = re.sub(r"\s+", "", iban).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
        return False
    digits = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(digits) % 97 == 1


def vat_id_valid(vat: str) -> bool:
    s = re.sub(r"\s+", "", vat).upper()
    if s.startswith("DE"):
        return re.fullmatch(r"DE\d{9}", s) is not None
    return re.fullmatch(r"(?:[A-Z]{2}|EL)[0-9A-Z+*]{2,13}", s) is not None


def arithmetic(inv: dict) -> list[str]:
    n = normalize(inv)
    out = []
    required = ["invoice_number", "issue_date", "type_code", "currency", "seller_name", "grand_total", "due_payable"]
    for f in required:
        if n[f] is None:
            out.append(f"missing:{f}")
    lines = [ln["net_amount"] for ln in n["lines"] if ln["net_amount"] is not None]
    if lines and n["line_total"] is not None and not _eq(sum(lines), n["line_total"]):
        out.append(f"BR-CO-10: lines sum {sum(lines)} != line_total {n['line_total']}")
    if n["line_total"] is not None and n["tax_basis_total"] is not None:
        expected = n["line_total"] - (n["allowance_total"] or 0) + (n["charge_total"] or 0)
        if not _eq(expected, n["tax_basis_total"]):
            out.append(f"BR-CO-13: line_total - allowances + charges = {expected} != tax_basis_total {n['tax_basis_total']}")
    if None not in (n["tax_basis_total"], n["tax_total"], n["grand_total"]):
        if not _eq(n["tax_basis_total"] + n["tax_total"], n["grand_total"]):
            out.append(f"BR-CO-15: tax_basis_total + tax_total != grand_total {n['grand_total']}")
    if None not in (n["grand_total"], n["due_payable"]):
        expected = n["grand_total"] - (n["prepaid_total"] or 0)
        if not _eq(expected, n["due_payable"]):
            out.append(f"BR-CO-16: grand_total - prepaid = {expected} != due_payable {n['due_payable']}")
    if n["iban"] and not iban_valid(n["iban"]):
        out.append("iban: checksum invalid")
    if n["seller_vat_id"] and not vat_id_valid(n["seller_vat_id"]):
        out.append("seller_vat_id: format invalid")
    if n["due_date"] and n["issue_date"] and n["due_date"] < n["issue_date"]:
        out.append("due_date before issue_date")
    return out
