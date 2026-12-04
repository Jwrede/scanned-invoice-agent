"""Command line: scan simulation, intake of scanned invoices, measurement."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import agent, gate, measure, scan
from .model import to_jsonable


def _intake(args) -> int:
    master = json.loads(Path(args.masterdata).read_text())
    first = agent.Extractor(args.model, args.recordings, mode=args.mode, effort=args.effort)
    second = agent.Extractor(args.second, args.recordings, mode=args.mode, effort=args.effort) if args.second else None
    posted: set[tuple[str, str]] = set()
    log = open(args.log, "a") if args.log else None
    rc = 0
    for stem in args.invoice:
        pages = scan.pages_of(args.scans, stem)
        if not pages:
            print(f"{stem}: no page images in {args.scans}", file=sys.stderr)
            rc = 2
            continue
        rec = first.extract(stem, pages, Path(args.scans).name)
        rec2 = second.extract(stem, pages, Path(args.scans).name) if second else None
        d = gate.decide(rec["output"], master, posted=posted, second=rec2["output"] if rec2 else None,
                        use_uncertain=args.unsure)
        inv_no = rec["output"].get("invoice_number")
        if d.auto and d.supplier_id and inv_no:
            posted.add((d.supplier_id, inv_no))
        entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "invoice": stem,
                 "status": d.status, "reasons": d.reasons, "supplier_id": d.supplier_id,
                 "model": args.model, "second": args.second, "cost_usd": round(
                     (rec["cost_usd"] or 0) + ((rec2 or {}).get("cost_usd") or 0), 5)}
        print(json.dumps(entry, ensure_ascii=False))
        if log:
            log.write(json.dumps({**entry, "data": to_jsonable(rec["output"])}, ensure_ascii=False) + "\n")
    if log:
        log.close()
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="scanned-invoice",
                                 description="Scanned invoices: vision extraction, EN 16931 checks, approval gate")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="render PDFs as simulated scans")
    s.add_argument("pdf", nargs="+")
    s.add_argument("--profile", choices=scan.PROFILES, default="office")
    s.add_argument("--out", required=True)

    s = sub.add_parser("scan-corpus", help="scan the whole corpus in all profiles")
    s.add_argument("--corpus", default="data/corpus")
    s.add_argument("--out", default="scans")

    s = sub.add_parser("intake", help="extract and gate scanned invoices (page images <scans>/<invoice>-<n>.png|jpg)")
    s.add_argument("invoice", nargs="+", help="invoice name (file stem of the page images)")
    s.add_argument("--scans", required=True, help="directory with the page images")
    s.add_argument("--masterdata", default="results/masterdata.json")
    s.add_argument("--recordings", default="recordings")
    s.add_argument("--mode", choices=["replay", "record"], default="replay")
    s.add_argument("--model", default="sonnet")
    s.add_argument("--second", default="haiku", help="second model that must agree on critical fields ('' = off)")
    s.add_argument("--unsure", action="store_true", help="hold invoices where the model reports a critical field as hard to read")
    s.add_argument("--effort", default=None)
    s.add_argument("--log", default=None, help="append decisions and data as JSON lines (audit log)")

    s = sub.add_parser("measure", help="run the measurement over corpus x profiles x models")
    s.add_argument("--corpus", default="data/corpus")
    s.add_argument("--scans", default="scans")
    s.add_argument("--recordings", default="recordings")
    s.add_argument("--mode", choices=["replay", "record"], default="replay")
    s.add_argument("--out", default="results")
    s.add_argument("--workers", type=int, default=3)
    s.add_argument("--effort", default=None)

    args = ap.parse_args(argv)
    if args.cmd == "scan":
        for pdf in args.pdf:
            for p in scan.scan_pdf(pdf, args.profile, args.out):
                print(p)
        return 0
    if args.cmd == "scan-corpus":
        print(measure.make_scans(args.corpus, args.out), "page images")
        return 0
    if args.cmd == "intake":
        return _intake(args)
    if args.cmd == "measure":
        summary = measure.run(args.corpus, args.scans, args.recordings, args.mode, args.out,
                              effort=args.effort, workers=args.workers)
        print((Path(args.out) / "summary.md").read_text())
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
