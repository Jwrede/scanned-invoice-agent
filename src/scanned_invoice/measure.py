"""Measurement: vision extraction from simulated scans against the XML embedded in the same ZUGFeRD/Factur-X file.

The embedded XML is the reference. Each invoice is scanned in three quality profiles (scan.py), each
scan is read by two models, and several gate variants decide on every reading. The interesting number
is how many invoices with a wrong critical field the gate would have posted without a person.
corpus, masterdata_from_truth and compare are taken from invoice-intake-agent (same author, MIT).
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import agent as agent_mod
from . import cii, gate, scan
from .model import CRITICAL_FIELDS, HEADER_FIELDS, normalize, to_jsonable


def corpus(corpus_dir: str | Path) -> list[Path]:
    """PDFs that carry structured data (the reference)."""
    excl_file = Path(corpus_dir) / "EXCLUDE.txt"
    excluded = set()
    if excl_file.exists():
        for ln in excl_file.read_text().splitlines():
            if ln.strip() and not ln.startswith("#"):
                excluded.add(ln.split(":", 1)[0].strip())
    out = []
    for p in sorted(Path(corpus_dir).glob("*.pdf")):
        if p.name not in excluded and cii.embedded_xml(p) is not None:
            out.append(p)
    return out


def masterdata_from_truth(truths: dict[str, dict]) -> dict:
    """Supplier and purchase order master data as an ERP would hold it before the invoices arrive.

    Suppliers come from the seller data of the reference XML. Each order reference becomes one open
    purchase order whose amount is the sum of the invoices that reference it (partial invoices then
    deviate from the order amount, which is what a real order would show).
    """
    suppliers: dict[str, dict] = {}
    pos: dict[tuple[str, str], dict] = {}
    for t in truths.values():
        n = normalize(t)
        # The samples reuse fictitious VAT IDs for differently named sellers, so the key includes the name.
        sid = f"{n['seller_vat_id'] or 'novat'}/{n['seller_name']}"
        s = suppliers.setdefault(sid, {"id": sid, "name": t["seller_name"], "vat_id": n["seller_vat_id"], "ibans": []})
        if n["iban"] and n["iban"] not in s["ibans"]:
            s["ibans"].append(n["iban"])
        if n["order_reference"] and n["grand_total"] is not None:
            key = (sid, n["order_reference"])
            po = pos.setdefault(key, {"po_number": n["order_reference"], "supplier_id": sid, "gross": 0,
                                      "currency": n["currency"] or "EUR"})
            po["gross"] = str(max(normalize({"grand_total": po["gross"]})["grand_total"], n["grand_total"]))
    return {"suppliers": sorted(suppliers.values(), key=lambda s: s["id"]),
            "purchase_orders": sorted(pos.values(), key=lambda p: (p["supplier_id"], p["po_number"]))}


# Optional totals: EN 16931 treats a missing BT-107, BT-108 or BT-113 as zero.
ZERO_IF_MISSING = {"allowance_total", "charge_total", "prepaid_total"}


def compare(truth: dict, got: dict) -> dict:
    t, g = normalize(truth), normalize(got)
    for f in ZERO_IF_MISSING:
        if t[f] is not None and t[f] == 0 and g[f] is None:
            g[f] = t[f]
        if g[f] is not None and g[f] == 0 and t[f] is None:
            g[f] = None
    fields = {}
    for f in HEADER_FIELDS:
        if t[f] is None:
            fields[f] = "extra" if g[f] is not None else "n/a"
        else:
            fields[f] = "ok" if t[f] == g[f] else "wrong"
    if t["lines"]:
        ta = Counter(ln["net_amount"] for ln in t["lines"])
        ga = Counter(ln["net_amount"] for ln in g["lines"])
        fields["lines"] = "ok" if ta == ga else "wrong"
    else:
        fields["lines"] = "n/a"
    critical_ok = all(fields[f] != "wrong" for f in CRITICAL_FIELDS)
    return {"fields": fields, "critical_ok": critical_ok,
            "wrong": {f: {"expected": to_jsonable(t)[f], "got": to_jsonable(g)[f]}
                      for f in HEADER_FIELDS if fields[f] == "wrong"}}


MODELS = ("haiku", "sonnet")

# name -> (model whose reading is posted, second reading required, use self-reported uncertainty)
VARIANTS = {
    "haiku": ("haiku", None, False),
    "haiku + unsure": ("haiku", None, True),
    "sonnet": ("sonnet", None, False),
    "sonnet + unsure": ("sonnet", None, True),
    "sonnet + haiku agree": ("sonnet", "haiku", False),
}


def make_scans(corpus_dir: str | Path, scans_dir: str | Path, profiles=scan.PROFILES) -> int:
    n = 0
    for p in corpus(corpus_dir):
        for prof in profiles:
            n += len(scan.scan_pdf(p, prof, Path(scans_dir) / prof))
    return n


def run(corpus_dir: str | Path, scans_dir: str | Path, recordings: str | Path, mode: str, out_dir: str | Path,
        profiles=scan.PROFILES, effort: str | None = None, workers: int = 3,
        policy: gate.Policy | None = None) -> dict:
    files = corpus(corpus_dir)
    truths = {p.stem: cii.read_einvoice(p) for p in files}
    master = masterdata_from_truth(truths)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "masterdata.json").write_text(json.dumps(master, indent=1, ensure_ascii=False) + "\n")
    extractors = {m: agent_mod.Extractor(m, recordings, mode=mode, effort=effort) for m in MODELS}

    jobs = [(prof, p.stem, m) for prof in profiles for p in files for m in MODELS]

    def read(job):
        prof, stem, m = job
        pages = scan.pages_of(Path(scans_dir) / prof, stem)
        return job, extractors[m].extract(stem, pages, prof)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        recs = dict(pool.map(read, jobs))

    summary = {"invoices": len(files), "profiles": {}}
    for prof in profiles:
        rows = []
        for p in files:
            truth = truths[p.stem]
            r = {m: recs[(prof, p.stem, m)] for m in MODELS}
            row = {"profile": prof, "doc": p.stem, "pages": r["haiku"].get("pages"),
                   "xml_gate": gate.decide(truth, master, policy=policy).status, "reads": {}, "variants": {}}
            for m in MODELS:
                row["reads"][m] = {"resolved_models": r[m].get("resolved_models"), "cost_usd": r[m]["cost_usd"],
                                   "duration_ms": r[m]["duration_ms"],
                                   "uncertain_fields": r[m]["output"].get("uncertain_fields") or [],
                                   **compare(truth, r[m]["output"])}
            for name, (main, second, use_unsure) in VARIANTS.items():
                d = gate.decide(r[main]["output"], master, policy=policy,
                                second=r[second]["output"] if second else None, use_uncertain=use_unsure)
                row["variants"][name] = {"status": d.status, "reasons": d.reasons,
                                         "critical_ok": row["reads"][main]["critical_ok"]}
            rows.append(row)
        with open(out_dir / f"{prof}.jsonl", "w") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        summary["profiles"][prof] = summarize(rows)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    (out_dir / "summary.md").write_text(render(summary))
    return summary


def summarize(rows: list[dict]) -> dict:
    out = {"reads": {}, "variants": {}, "xml_auto_posted": sum(1 for r in rows if r["xml_gate"] == "post")}
    for m in MODELS:
        reads = [r["reads"][m] for r in rows]
        per_field = {}
        for f in HEADER_FIELDS + ["lines"]:
            vals = [x["fields"][f] for x in reads if x["fields"][f] in ("ok", "wrong")]
            per_field[f] = {"ok": vals.count("ok"), "n": len(vals)}
        checked = sum(v["n"] for v in per_field.values())
        ok = sum(v["ok"] for v in per_field.values())
        durs = sorted(x["duration_ms"] or 0 for x in reads)
        wrong_crit = Counter(f for x in reads for f in CRITICAL_FIELDS if x["fields"][f] == "wrong")
        unsure_hit = sum(1 for x in reads if not x["critical_ok"]
                         and any(f in x["uncertain_fields"] for f in CRITICAL_FIELDS if x["fields"][f] == "wrong"))
        out["reads"][m] = {
            "resolved_models": sorted({mm for x in reads for mm in (x.get("resolved_models") or [])}),
            "fields_ok": ok, "fields_checked": checked, "field_accuracy": round(ok / checked, 4) if checked else None,
            "per_field": per_field,
            "invoices_critical_ok": sum(1 for x in reads if x["critical_ok"]),
            "wrong_critical_fields": dict(sorted(wrong_crit.items())),
            "critical_errors_flagged_unsure": unsure_hit,
            "invoices_flagged_unsure": sum(1 for x in reads if x["uncertain_fields"]),
            "cost_usd_total": round(sum(x["cost_usd"] or 0 for x in reads), 4),
            "duration_ms_median": int(statistics.median(durs)) if durs else None,
            "duration_ms_p90": durs[int(0.9 * (len(durs) - 1))] if durs else None,
        }
    for name, (main, second, _) in VARIANTS.items():
        v = [r["variants"][name] for r in rows]
        auto = [x for x in v if x["status"] == "post"]
        wrong = [x for x in v if not x["critical_ok"]]
        cost = out["reads"][main]["cost_usd_total"] + (out["reads"][second]["cost_usd_total"] if second else 0)
        out["variants"][name] = {
            "auto_posted": len(auto),
            "silent_errors": sum(1 for x in auto if not x["critical_ok"]),
            "critical_errors": len(wrong),
            "errors_held": sum(1 for x in wrong if x["status"] == "review"),
            "correct_held": sum(1 for x in v if x["critical_ok"] and x["status"] == "review"),
            "cost_usd_per_invoice": round(cost / len(rows), 5) if rows else None,
        }
    return out


def render(summary: dict) -> str:
    profs = list(summary["profiles"])
    s = summary["profiles"]
    n = summary["invoices"]
    lines = [f"# Measurement: {n} ZUGFeRD/Factur-X invoices as simulated scans, vision extraction vs embedded XML",
             "", "## Reading quality per model", "",
             "| Model | " + " | ".join(profs) + " |", "|---|" + "---|" * len(profs)]
    for m in MODELS:
        lines.append(f"| {m}: fields correct | " + " | ".join(
            f"{s[p]['reads'][m]['fields_ok']}/{s[p]['reads'][m]['fields_checked']} "
            f"({100 * s[p]['reads'][m]['field_accuracy']:.1f} %)" for p in profs) + " |")
        lines.append(f"| {m}: invoices without critical error | " + " | ".join(
            f"{s[p]['reads'][m]['invoices_critical_ok']}/{n}" for p in profs) + " |")
        lines.append(f"| {m}: critical errors the model flagged as hard to read | " + " | ".join(
            f"{s[p]['reads'][m]['critical_errors_flagged_unsure']}/{n - s[p]['reads'][m]['invoices_critical_ok']}"
            for p in profs) + " |")
        lines.append(f"| {m}: duration per invoice, median / p90 (s) | " + " | ".join(
            f"{s[p]['reads'][m]['duration_ms_median'] / 1000:.1f} / {s[p]['reads'][m]['duration_ms_p90'] / 1000:.1f}"
            for p in profs) + " |")
    lines += ["", "## Gate variants: posted automatically / posted with a critical error (silent) / "
              "critical errors held for review / invoices without critical error held anyway / cost per invoice (USD)", "",
              "| Gate | " + " | ".join(profs) + " |", "|---|" + "---|" * len(profs)]
    for name in VARIANTS:
        lines.append(f"| {name} | " + " | ".join(
            f"{s[p]['variants'][name]['auto_posted']}/{n} posted, {s[p]['variants'][name]['silent_errors']} silent, "
            f"{s[p]['variants'][name]['errors_held']}/{s[p]['variants'][name]['critical_errors']} held, "
            f"{s[p]['variants'][name]['correct_held']} correct held, "
            f"{s[p]['variants'][name]['cost_usd_per_invoice']:.4f}" for p in profs) + " |")
    lines.append("| XML path (same gate on the embedded XML) | " + " | ".join(
        f"{s[p]['xml_auto_posted']}/{n} posted" for p in profs) + " |")
    lines += ["", "## Wrong critical fields per model and profile", ""]
    for m in MODELS:
        for p in profs:
            w = s[p]["reads"][m]["wrong_critical_fields"]
            lines.append(f"- {m}, {p}: " + (", ".join(f"{k} {v}" for k, v in w.items()) if w else "none"))
    return "\n".join(lines) + "\n"
