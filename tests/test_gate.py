from scanned_invoice import checks, gate

MASTER = {
    "suppliers": [{"id": "S1", "name": "Lieferant GmbH", "vat_id": "DE123456789", "ibans": ["DE02120300000000202051"]}],
    "purchase_orders": [{"po_number": "PO-1", "supplier_id": "S1", "gross": "119.00"}],
}

INV = {
    "invoice_number": "R-1", "issue_date": "2026-11-02", "type_code": "380", "currency": "EUR",
    "seller_name": "Lieferant GmbH", "seller_vat_id": "DE123456789", "buyer_name": "Kunde AG",
    "order_reference": "PO-1", "due_date": "2026-12-02", "iban": "DE02120300000000202051",
    "line_total": "100.00", "allowance_total": None, "charge_total": None, "tax_basis_total": "100.00",
    "tax_total": "19.00", "grand_total": "119.00", "prepaid_total": None, "due_payable": "119.00",
    "lines": [{"name": "Ware", "quantity": "1", "net_amount": "100.00"}], "uncertain_fields": [],
}


def test_clean_invoice_posts():
    d = gate.decide(INV, MASTER)
    assert d.status == "post", d.reasons
    assert d.supplier_id == "S1"


def test_second_reading_must_agree_on_critical_fields():
    other = {**INV, "iban": "DE02120300000000202052", "buyer_name": "Kunde AG Mitte"}
    d = gate.decide(INV, MASTER, second=other)
    assert d.status == "review"
    assert d.reasons == ["second reading differs: iban"]  # buyer_name is not critical
    assert gate.decide(INV, MASTER, second=dict(INV)).status == "post"


def test_formatting_differences_are_not_disagreements():
    other = {**INV, "grand_total": "119.0", "issue_date": "02.11.2026", "iban": "DE02 1203 0000 0000 2020 51"}
    assert gate.disagreements(INV, other) == []


def test_unsure_only_counts_when_enabled_and_critical():
    inv = {**INV, "uncertain_fields": ["iban", "buyer_name"]}
    assert gate.decide(inv, MASTER).status == "post"
    d = gate.decide(inv, MASTER, use_uncertain=True)
    assert d.reasons == ["model reports iban as hard to read"]


def test_misread_digit_breaks_arithmetic_or_master_data():
    # 119.00 read as 113.00: BR-CO-15 and the purchase order check catch it
    d = gate.decide({**INV, "grand_total": "113.00", "due_payable": "113.00"}, MASTER)
    assert any(r.startswith("BR-CO-15") for r in d.reasons)
    # one IBAN digit misread: checksum fails
    assert "iban: checksum invalid" in checks.arithmetic({**INV, "iban": "DE02120300000000202057"})


def test_iban_not_in_master_data():
    d = gate.decide({**INV, "iban": "DE89370400440532013000"}, MASTER)
    assert "iban: differs from supplier master data" in d.reasons
