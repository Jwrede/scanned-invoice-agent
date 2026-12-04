# scanned-invoice-agent

Accounts payable for supplier invoices that still arrive on paper: a vision LLM (Claude via
`claude -p`) reads the scanned pages and returns the EN 16931 fields, plain code checks them
(EN 16931 sums, IBAN checksum, VAT ID, supplier and purchase order master data), and an approval
gate decides whether the invoice is posted automatically or goes to a person. A scan has no text
layer to check the values against, so the gate can require a second, independent reading by
another model that agrees on every critical field.

The repository contains a measurement with a known correct answer: 35 public ZUGFeRD/Factur-X
sample invoices are turned into simulated scans in three quality levels (clean, office scanner,
fax), and every reading is compared with the XML embedded in the original PDF. The question it
answers is how many invoices with a wrong amount, IBAN, VAT ID, date or invoice number each gate
variant would have posted without a person, and what the reading costs.

This is a work sample with a measurement on public sample invoices and simulated scans. It has not
been run on a company's real invoice flow or on real paper scans.

## Why

- Inbound invoices in Germany are still mostly not structured. In an IW Consult study of
  Mittelstand firms 19 % arrive as structured e-invoices, 55 % as PDF or other unstructured
  digital formats and 26 % on paper (it-daily, 13.08.2026: https://www.it-daily.net/?p=184695).
  In the "E-Rechnungs-Monitor" of the accounting service Norman (inbound invoices of freelancers
  and small firms, status October 2026) 3.9 % of the inbound invoices in 2026 were real
  e-invoices; "gewöhnliche PDFs, Scans und Fotos zählen nicht", and four of five active firms had
  not received a single e-invoice in 2026
  (https://norman.finance/de/blog/e-rechnung-monitor).
- Invoices that need a person are expensive: Ardent Partners reports an average invoice exception
  rate of 18.4 % and an average processing cost of 9.84 USD per invoice (State of ePayables,
  22.01.2026:
  https://payablesplace.ardentpartners.com/2026/01/state-of-epayables-part-nine-ap-benchmarks-and-best-in-class-performance/).
- Companies pay external people for exactly this. Examples on freelancermap:
  - "Senior Full-Stack KI-Entwickler und Solution Architect für ERP-MVP" (16.07.2026):
    "Dokumentenmanagement, OCR und KI-gestützte Datenextraktion", "konfigurierbare Rechnungs-,
    Prüfungs- und Freigabeworkflows", "kontrollierter KI-Pipelines mit strukturierten
    JSON-Ausgaben"
    (https://www.freelancermap.de/projekt/senior-full-stack-ki-entwickler-und-solution-architect-fuer-erp-mvp).
  - "SAP xSuite Invoice Berater" (Amoria Bond, 16.11.2026, start 01.12.2026, 6 months): xSuite
    Invoice and xSuite Capture, "Automatisierung der elektronischen
    Eingangsrechnungsverarbeitung", XRechnung in S/4HANA
    (https://www.freelancermap.de/projekt/sap-xsuite-invoice-berater-m-w-d-3-5-tage-woche-6-monate-95-prozent-remote).
  - "Dokumenten- und Automation Consultant" (Amoria Bond, 15.10.2026): "Integrate OCR and
    AI-based solutions into existing enterprise environments", invoice automation platforms
    such as Hypatos AI, ABBYY, Kofax
    (https://www.freelancermap.de/projekt/dokumenten-und-automation-consultant-nearshore-possible-100-prozent-remote-long-term).

Vision models read clean invoices well, so a pilot on a handful of scans looks finished. What
decides whether it can run without a person reading every invoice is the error that passes all
checks: a misread digit in a total or an IBAN that still adds up. This repository measures how
often that happens per scan quality and which control catches it.

## How it works

```
 paper invoice --scan--> page images (PNG/JPEG)
                               |
                               v
             agent.Extractor (claude -p, only the Read tool, JSON schema)   x 2 models
                               |  recorded: output, cost, duration, self-reported unreadable fields
                               v
             gate.decide  (plain code, the LLM does not decide)
               - required fields, EN 16931 sums BR-CO-10, BR-CO-13, BR-CO-15, BR-CO-16
               - IBAN checksum, VAT ID format, due date after issue date
               - supplier by VAT ID in master data, IBAN must be one of the supplier's IBANs
               - order reference must be an open purchase order, amount within tolerance
               - no PO: amount limit; credit notes, corrections, foreign currency: person
               - optional: second reading by another model must agree on every critical field
               - optional: hold if the model reports a critical field as hard to read
                               |
                 post  <-------+-------> review queue (reasons), audit log (JSON lines)
```

Critical fields (a wrong value changes what is paid, to whom, or how it is booked): invoice
number, issue date, document type, currency, seller VAT ID, IBAN, tax basis, tax total, grand total,
amount due.

Components:

- `scan.py`: renders the PDF with poppler and degrades it with Pillow (seeded, so the same input gives
  the same bytes). Profiles: `clean` (150 dpi grayscale PNG), `office` (gray paper, skew up to
  1.5 degrees, blur, noise, 150 dpi JPEG quality 50), `fax` (skew up to 2.5 degrees, 100 dpi,
  speckles, 1 bit black and white). The images used in the measurement are committed in `scans/`.
- `agent.py`: `claude -p` with `--tools Read` (to open the page images), no MCP servers, no
  settings, no session files, a JSON schema for the output and a budget limit per call. Every
  call is recorded in `recordings/<model>/<profile>/<invoice>.json`; the key covers the system
  prompt, schema, model, effort and the bytes of every page image.
- `checks.py`, `gate.py`: the deterministic checks and the gate. Taken from
  [invoice-intake-agent](https://github.com/Jwrede/invoice-intake-agent) (PDF text path) and
  extended with the second reading and the self-reported uncertainty.
- `cii.py`: reads the XML embedded in the ZUGFeRD/Factur-X PDF; only used as the reference.
- `measure.py`: 35 invoices x 3 profiles x 2 models, five gate variants, results in `results/`.

## Measurement

Setup: 35 hybrid invoices from the public ZUGFeRD corpus (`data/corpus`, Apache 2.0; FeRD,
intarsys, Mustang project, FNFE-MPE samples, German and French, 1 to 4 pages, 84 pages in total).
Every invoice in three scan profiles, every scan read once by `claude-haiku-5-5` and once by
`claude-sonnet-5-5` via `claude -p` (Claude Code 2.1.336, default effort), 210 calls, run on
04.12.2026. Supplier and purchase order master data are derived from the reference XML
(`results/masterdata.json`), as an ERP would hold them before the invoices arrive. Costs are the
list prices reported by `claude -p`.

<!-- results -->
Reading quality (35 invoices per profile; a critical error is a wrong value in one of the ten critical fields):

| | clean | office | fax |
|---|---|---|---|
| haiku: fields correct | 96.5 % | 96.5 % | 91.7 % |
| haiku: invoices with a critical error | 5 | 8 | 13 |
| haiku: of these, flagged by the model as hard to read | 0 | 0 | 9 |
| haiku: cost per invoice (USD) | 0.0025 | 0.0025 | 0.0020 |
| haiku: duration per invoice, median (s) | 7.3 | 8.3 | 9.3 |
| sonnet: fields correct | 96.1 % | 96.3 % | 94.7 % |
| sonnet: invoices with a critical error | 1 | 1 | 5 |
| sonnet: of these, flagged by the model as hard to read | 0 | 0 | 3 |
| sonnet: cost per invoice (USD) | 0.0433 | 0.0439 | 0.0296 |
| sonnet: duration per invoice, median (s) | 7.2 | 7.5 | 8.3 |

Gate variants. Each cell: posted automatically / posted with a critical error (silent error) / invoices without critical error that were held anyway:

| Gate | clean | office | fax | cost per invoice, office (USD) |
|---|---|---|---|---|
| haiku | 12 / **0** / 18 | 12 / **0** / 15 | 10 / **1** / 13 | 0.0025 |
| haiku + unsure | 12 / **0** / 18 | 11 / **0** / 16 | 4 / **0** / 18 | 0.0025 |
| sonnet | 12 / **0** / 22 | 12 / **0** / 22 | 12 / **0** / 18 | 0.0439 |
| sonnet + unsure | 12 / **0** / 22 | 12 / **0** / 22 | 8 / **0** / 22 | 0.0439 |
| sonnet + haiku agree | 12 / **0** / 22 | 11 / **0** / 23 | 9 / **0** / 21 | 0.0464 |
| same gate on the embedded XML | 21 | 21 | 21 | 0 |

Full tables per field: `results/summary.md`; every reading with its comparison and every gate
decision with its reasons: `results/<profile>.jsonl`; raw model answers: `recordings/`. The 210
calls took 11 minutes with three in parallel and cost 4.33 USD (Haiku 0.25, Sonnet 4.09).

What the numbers show:

- On the clean and the office scans neither model misread a critical value. All critical errors
  there are values left empty (for example a document type that is not printed as a code) or the
  sign convention of the French credit note (the models return negative amounts, the XML has
  positive amounts with type 381; the gate holds credit notes anyway). The office profile (noise,
  blur, JPEG) cost Haiku no accuracy compared with the clean scan.
- At fax quality (100 dpi, 1 bit) Haiku misread 8 critical values in 7 invoices: a grand total
  23.54 as 33.54, single digits in three IBANs and two VAT IDs, GBP as EUR, and an issue date.
  Sonnet misread none; where it could not read a value it returned null (7 values), which the
  gate treats as missing.
- Six of Haiku's misreads were caught by the checks that would also run on a clean e-invoice: IBAN
  checksum, IBAN not in the supplier master data, VAT ID not in master data, EN 16931 sums,
  purchase order amount. GBP read as EUR was held only for an unrelated reason (an order number
  without open purchase order); the gate has no check that would have caught it on its own.
- The one silent error: the English-layout French invoice prints the issue date as `11/03/2017`
  (month first, as the payment date `11/17/2017` on the same page shows). On the fax scan Haiku
  read it as 11 March, on the clean and office scans as 3 November. Every sum and master data
  check passes, so plain Haiku posted it. Both additional controls caught it: Haiku listed a
  critical field as hard to read, and the second reading by Sonnet disagreed on the date.
- The price of the additional controls is review work. At fax quality, holding on the model's own
  uncertainty dropped Haiku's automatic postings from 10 to 4. The second reading costs one
  extra call per invoice and held 0 to 3 more correct invoices than Sonnet alone.
- Fewer invoices are posted automatically from a reading (9 to 12 of 35) than from the embedded
  XML with the same gate (21 of 35). The difference comes mostly from non-critical totals (line
  total, prepaid amount, allowances) read differently from the XML, so that the EN 16931 sums do
  not add up and the gate holds the invoice. This is a property of the extraction, not of the scan
  quality: Sonnet posts 12 of 35 in the clean and the office profile alike, and the PDF text path
  in invoice-intake-agent (different prompt, run on 25.11.2026) posted 11 to 13 of 35.
- Sonnet costs 15 to 18 times as much per invoice as Haiku (0.03 to 0.04 USD against 0.002 to
  0.003 USD). The 1 bit fax images are smaller and make Sonnet cheaper there.
<!-- /results -->

## Limits

- The scans are simulated from clean PDFs (noise, blur, skew, resolution, binarization). Real
  paper adds stamps, handwriting, folds, coffee rings, photos taken with a phone and pages in the
  wrong order. The numbers are a lower bound for the error rate on real mail room scans.
- 35 invoices from mostly one source family (FeRD examples, several variants of the same layout).
  One run per model and profile, no repetitions, so differences of one or two invoices are within
  the noise.
- The master data come from the reference XML. In a real ERP they are incomplete or outdated,
  which makes the master data checks weaker than here.
- Vision extraction goes through `claude -p` with the Read tool because that is what was available
  for the measurement. A production system would send the images through the API directly, with
  a data processing agreement for the invoice data.
- The gate posts the reading of one model. It does not write a corrected value back when the two
  readings differ; that is the person's job in the review queue.
- No XRechnung output and no KoSIT validation: the scans are read into the EN 16931 fields that
  the gate needs, not into a complete e-invoice.

## Install

```
pip install -e .[dev]          # Python 3.10+, needs poppler-utils (pdftoppm) for scanning
pytest                         # no LLM: recordings are replayed
```

Recording new readings needs Claude Code (`claude` on PATH, logged in):

```
scanned-invoice scan-corpus                      # page images into scans/<profile>/
scanned-invoice measure --mode record --workers 3
scanned-invoice measure                          # replay, rewrites results/
```

## Example

Three invoices from the fax profile, Sonnet's reading posted only if Haiku agrees on every critical
field (replayed from the recordings, so no LLM call is needed):

```
$ scanned-invoice intake --scans scans/fax --log audit.jsonl \
    EN16931_Einfach Facture_UE_BASICWL EN16931_Rabatte
{"invoice": "EN16931_Einfach", "status": "post", "reasons": [], "supplier_id": "DE123456789/lieferant", "model": "sonnet", "second": "haiku", "cost_usd": 0.02606, ...}
{"invoice": "Facture_UE_BASICWL", "status": "review", "reasons": ["second reading differs: issue_date"], "supplier_id": "FR11999999998/au bon moulin", ...}
{"invoice": "EN16931_Rabatte", "status": "review", "reasons": ["BR-CO-13: line_total - allowances + charges = 223.23 != tax_basis_total 193.77", "BR-CO-16: grand_total - prepaid = 265.07 != due_payable 165.07", "second reading differs: order_reference", "duplicate: invoice number already posted for this supplier", "amount 215.07 deviates from purchase order 197.65 by more than 5.00"], ...}
```

The same French invoice with Haiku alone is posted with the wrong date:

```
$ scanned-invoice intake --scans scans/fax --model haiku --second '' Facture_UE_BASICWL
{"invoice": "Facture_UE_BASICWL", "status": "post", "reasons": [], "model": "haiku", "second": "", "cost_usd": 0.00147, ...}
```

`audit.jsonl` holds every decision with the extracted data, for the review queue and for audits.


## License

MIT. The sample invoices in `data/corpus` are from https://github.com/ZUGFeRD/corpus (Apache
License 2.0, see `data/corpus/LICENSE-corpus`); all parties in them are fictitious.
