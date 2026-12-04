# Measurement: 35 ZUGFeRD/Factur-X invoices as simulated scans, vision extraction vs embedded XML

## Reading quality per model

| Model | clean | office | fax |
|---|---|---|---|
| haiku: fields correct | 547/567 (96.5 %) | 547/567 (96.5 %) | 520/567 (91.7 %) |
| haiku: invoices without critical error | 30/35 | 27/35 | 22/35 |
| haiku: critical errors the model flagged as hard to read | 0/5 | 0/8 | 9/13 |
| haiku: duration per invoice, median / p90 (s) | 7.3 / 10.0 | 8.3 / 10.8 | 9.3 / 12.5 |
| sonnet: fields correct | 545/567 (96.1 %) | 546/567 (96.3 %) | 537/567 (94.7 %) |
| sonnet: invoices without critical error | 34/35 | 34/35 | 30/35 |
| sonnet: critical errors the model flagged as hard to read | 0/1 | 0/1 | 3/5 |
| sonnet: duration per invoice, median / p90 (s) | 7.2 / 10.1 | 7.5 / 11.1 | 8.3 / 12.1 |

## Gate variants: posted automatically / posted with a critical error (silent) / critical errors held for review / invoices without critical error held anyway / cost per invoice (USD)

| Gate | clean | office | fax |
|---|---|---|---|
| haiku | 12/35 posted, 0 silent, 5/5 held, 18 correct held, 0.0025 | 12/35 posted, 0 silent, 8/8 held, 15 correct held, 0.0025 | 10/35 posted, 1 silent, 12/13 held, 13 correct held, 0.0020 |
| haiku + unsure | 12/35 posted, 0 silent, 5/5 held, 18 correct held, 0.0025 | 11/35 posted, 0 silent, 8/8 held, 16 correct held, 0.0025 | 4/35 posted, 0 silent, 13/13 held, 18 correct held, 0.0020 |
| sonnet | 12/35 posted, 0 silent, 1/1 held, 22 correct held, 0.0433 | 12/35 posted, 0 silent, 1/1 held, 22 correct held, 0.0439 | 12/35 posted, 0 silent, 5/5 held, 18 correct held, 0.0296 |
| sonnet + unsure | 12/35 posted, 0 silent, 1/1 held, 22 correct held, 0.0433 | 12/35 posted, 0 silent, 1/1 held, 22 correct held, 0.0439 | 8/35 posted, 0 silent, 5/5 held, 22 correct held, 0.0296 |
| sonnet + haiku agree | 12/35 posted, 0 silent, 1/1 held, 22 correct held, 0.0458 | 11/35 posted, 0 silent, 1/1 held, 23 correct held, 0.0464 | 9/35 posted, 0 silent, 5/5 held, 21 correct held, 0.0316 |
| XML path (same gate on the embedded XML) | 21/35 posted | 21/35 posted | 21/35 posted |

## Wrong critical fields per model and profile

- haiku, clean: due_payable 1, grand_total 1, tax_basis_total 1, tax_total 1, type_code 4
- haiku, office: due_payable 1, grand_total 1, tax_basis_total 1, tax_total 1, type_code 7
- haiku, fax: currency 4, due_payable 1, grand_total 2, iban 6, issue_date 1, seller_vat_id 5, tax_basis_total 1, tax_total 3, type_code 1
- sonnet, clean: due_payable 1, grand_total 1, tax_basis_total 1, tax_total 1
- sonnet, office: due_payable 1, grand_total 1, tax_basis_total 1, tax_total 1
- sonnet, fax: due_payable 1, grand_total 1, iban 2, seller_vat_id 2, tax_basis_total 1, tax_total 3
