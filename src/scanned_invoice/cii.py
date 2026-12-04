"""Read structured e-invoices: UN/CEFACT CII (ZUGFeRD 2.x, Factur-X, XRechnung CII), embedded in PDF or standalone.

Taken from invoice-intake-agent (same author, MIT). Here it only supplies the reference data.
"""

from __future__ import annotations

from pathlib import Path

from lxml import etree

XML_ATTACHMENT_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "ZUGFeRD-invoice.xml")


class NotAnEInvoice(Exception):
    pass


def embedded_xml(pdf_path: str | Path) -> bytes | None:
    """Return the CII XML attached to a ZUGFeRD/Factur-X PDF, or None for a plain PDF."""
    import pypdf

    reader = pypdf.PdfReader(str(pdf_path))
    attachments = reader.attachments or {}
    for name in XML_ATTACHMENT_NAMES:
        if name in attachments:
            return attachments[name][0]
    for name, data in attachments.items():
        if name.lower().endswith(".xml"):
            return data[0]
    return None


def _first(node, path: str):
    """Evaluate a slash path of local names below node and return the first element or None."""
    expr = "./" + "/".join(f"*[local-name()='{p}']" for p in path.split("/"))
    hits = node.xpath(expr)
    return hits[0] if hits else None


def _text(node, path: str) -> str | None:
    el = _first(node, path)
    if el is None or el.text is None:
        return None
    t = el.text.strip()
    return t or None


def parse_cii(xml: bytes) -> dict:
    root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    if etree.QName(root).localname != "CrossIndustryInvoice":
        raise NotAnEInvoice(f"root element is {etree.QName(root).localname}, expected CrossIndustryInvoice")
    doc = _first(root, "ExchangedDocument")
    tx = _first(root, "SupplyChainTradeTransaction")
    agreement = _first(tx, "ApplicableHeaderTradeAgreement")
    settlement = _first(tx, "ApplicableHeaderTradeSettlement")
    seller = _first(agreement, "SellerTradeParty")
    buyer = _first(agreement, "BuyerTradeParty")
    totals = _first(settlement, "SpecifiedTradeSettlementHeaderMonetarySummation")
    currency = _text(settlement, "InvoiceCurrencyCode")

    vat_id = None
    if seller is not None:
        for reg in seller.xpath("./*[local-name()='SpecifiedTaxRegistration']/*[local-name()='ID']"):
            if reg.get("schemeID") == "VA" and reg.text:
                vat_id = reg.text.strip()
                break

    iban = None
    for means in settlement.xpath("./*[local-name()='SpecifiedTradeSettlementPaymentMeans']"):
        iban = _text(means, "PayeePartyCreditorFinancialAccount/IBANID")
        if iban:
            break

    tax_total = None
    if totals is not None:
        for el in totals.xpath("./*[local-name()='TaxTotalAmount']"):
            if el.get("currencyID") in (None, currency):
                tax_total = el.text.strip()
                break

    lines = []
    for item in tx.xpath("./*[local-name()='IncludedSupplyChainTradeLineItem']"):
        lines.append(
            {
                "name": _text(item, "SpecifiedTradeProduct/Name"),
                "quantity": _text(item, "SpecifiedLineTradeDelivery/BilledQuantity"),
                "net_amount": _text(
                    item, "SpecifiedLineTradeSettlement/SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount"
                ),
            }
        )

    def total(name):
        return _text(totals, name) if totals is not None else None

    return {
        "invoice_number": _text(doc, "ID"),
        "issue_date": _text(doc, "IssueDateTime/DateTimeString"),
        "type_code": _text(doc, "TypeCode"),
        "currency": currency,
        "seller_name": _text(seller, "Name") if seller is not None else None,
        "seller_vat_id": vat_id,
        "buyer_name": _text(buyer, "Name") if buyer is not None else None,
        "order_reference": _text(agreement, "BuyerOrderReferencedDocument/IssuerAssignedID"),
        "due_date": _text(settlement, "SpecifiedTradePaymentTerms/DueDateDateTime/DateTimeString"),
        "iban": iban,
        "line_total": total("LineTotalAmount"),
        "allowance_total": total("AllowanceTotalAmount"),
        "charge_total": total("ChargeTotalAmount"),
        "tax_basis_total": total("TaxBasisTotalAmount"),
        "tax_total": tax_total,
        "grand_total": total("GrandTotalAmount"),
        "prepaid_total": total("TotalPrepaidAmount"),
        "due_payable": total("DuePayableAmount"),
        "lines": lines,
    }


def read_einvoice(path: str | Path) -> dict | None:
    """Parse a structured invoice from a .xml file or a hybrid PDF. Returns None for a PDF without XML."""
    path = Path(path)
    if path.suffix.lower() == ".xml":
        return parse_cii(path.read_bytes())
    xml = embedded_xml(path)
    return parse_cii(xml) if xml else None
