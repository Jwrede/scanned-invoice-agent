"""Vision extraction: page images of a scanned invoice in, EN 16931 fields out.

`claude -p` gets the image paths and may use only the Read tool (to look at the images). No MCP
servers, no settings, no session files. Every call is recorded (structured output, cost, duration)
under recordings/<model>/<profile>/<invoice>.json, so tests and CI replay it without an LLM.
The recording key covers the system prompt, the schema, model, effort and the bytes of every page
image; a changed image or prompt makes the old recording unusable in replay mode.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

from .model import HEADER_FIELDS

SYSTEM_PROMPT = """You extract data from scanned supplier invoices for an accounts payable system.
You receive the page images of one invoice (a paper invoice that was scanned or faxed). Read every page
with the Read tool, then return the fields of EN 16931 (the European e-invoice semantic model) exactly
as printed. Rules:
- Copy identifiers (invoice number, VAT ID, IBAN, order reference) character by character.
- Amounts: decimal string with a dot and two decimals, for example "1234.50". Negative only if the invoice prints it negative.
- Dates: ISO format YYYY-MM-DD.
- type_code: the UNTDID 1001 code of the document (380 commercial invoice, 381 credit note, 384 corrected invoice,
  389 self-billed invoice, 326 partial invoice, 875/876/877 partial construction invoices, 204, 386, 387, 575, 751 and so on).
  Use the code printed on the document if there is one.
- seller = the party that issued the invoice; buyer = the invoice recipient.
- seller_vat_id: the VAT identification number (USt-IdNr., VAT ID), not the local tax number.
- order_reference: the buyer's purchase order number (Bestellnummer), if printed.
- iban: the IBAN the payment should go to, if printed.
- line_total = sum of line net amounts; tax_basis_total = total without VAT; tax_total = total VAT;
  grand_total = total with VAT; prepaid_total = amounts already paid; due_payable = amount due for payment.
- lines: one entry per invoice line with its own net amount.
- Use null for anything the invoice does not show. Never guess or compute a value that is not printed,
  except line_total when only the line amounts are printed.
- uncertain_fields: names of the fields where at least one character was hard to read in the scan
  (noise, blur, broken characters). Give your best reading in the field and list its name here."""

_str = {"type": ["string", "null"]}

SCHEMA = {
    "type": "object",
    "properties": {
        **{f: _str for f in HEADER_FIELDS},
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": _str, "quantity": _str, "net_amount": _str},
                "required": ["name", "quantity", "net_amount"],
            },
        },
        "uncertain_fields": {"type": "array", "items": {"type": "string"}},
    },
    "required": HEADER_FIELDS + ["lines", "uncertain_fields"],
}


class ExtractionError(Exception):
    pass


def image_key(pages: list[Path], model: str, effort: str | None) -> str:
    h = hashlib.sha256()
    h.update(SYSTEM_PROMPT.encode())
    h.update(json.dumps(SCHEMA, sort_keys=True).encode())
    h.update(f"{model}|{effort}|".encode())
    for p in pages:
        h.update(hashlib.sha256(Path(p).read_bytes()).digest())
    return h.hexdigest()[:16]


class Extractor:
    """Calls `claude -p` or replays a recording.

    mode "replay": only recordings, fails if one is missing or stale (CI).
    mode "record": call the model when the recording is missing or stale, then store it.
    """

    def __init__(self, model: str, recordings: str | Path, mode: str = "replay", effort: str | None = None,
                 timeout: int = 300, max_budget_usd: float = 0.50):
        self.model = model
        self.effort = effort
        self.mode = mode
        self.timeout = timeout
        self.max_budget_usd = max_budget_usd
        self.dir = Path(recordings) / model.replace("/", "_")

    def extract(self, doc_id: str, pages: list[Path], profile: str = "adhoc") -> dict:
        if not pages:
            raise ExtractionError(f"{doc_id}: no page images")
        path = self.dir / profile / f"{doc_id}.json"
        key = image_key(pages, self.model, self.effort)
        if path.exists():
            rec = json.loads(path.read_text())
            if rec.get("key") == key:
                return rec
            if self.mode == "replay":
                raise ExtractionError(f"recording {path} was made for different images or prompt (key mismatch)")
        elif self.mode == "replay":
            raise ExtractionError(f"no recording {path}; run with --mode record")
        rec = self._call(pages)
        rec["key"] = key
        rec["doc_id"] = doc_id
        rec["profile"] = profile
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
        return rec

    def _call(self, pages: list[Path]) -> dict:
        pages = [Path(p).resolve() for p in pages]
        cmd = [
            "claude", "-p",
            "--model", self.model,
            "--tools", "Read",
            "--allowedTools", "Read",
            "--strict-mcp-config",
            "--setting-sources", "",
            "--no-session-persistence",
            "--system-prompt", SYSTEM_PROMPT,
            "--output-format", "json",
            "--json-schema", json.dumps(SCHEMA),
            "--max-budget-usd", str(self.max_budget_usd),
        ]
        if self.effort:
            cmd += ["--effort", self.effort]
        prompt = (f"The invoice has {len(pages)} page(s). Read each page image in this order, then extract:\n"
                  + "\n".join(str(p) for p in pages))
        t0 = time.monotonic()
        last_err = ""
        for attempt in range(3):
            try:
                p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=self.timeout,
                                   cwd=str(pages[0].parent))
            except subprocess.TimeoutExpired:
                last_err = f"timeout after {self.timeout}s"
                continue
            if p.returncode == 0:
                try:
                    out = json.loads(p.stdout)
                except json.JSONDecodeError:
                    last_err = "invalid JSON from claude -p"
                    continue
                if out.get("is_error") or out.get("structured_output") is None:
                    last_err = str(out.get("result") or out.get("subtype"))[:300]
                    continue
                return {
                    "model": self.model,
                    "effort": self.effort,
                    "resolved_models": sorted((out.get("modelUsage") or {}).keys()),
                    "output": out["structured_output"],
                    "pages": len(pages),
                    "num_turns": out.get("num_turns"),
                    "cost_usd": out.get("total_cost_usd"),
                    "duration_ms": out.get("duration_ms"),
                    "wall_ms": int((time.monotonic() - t0) * 1000),
                    "attempts": attempt + 1,
                    "usage": {k: (out.get("usage") or {}).get(k) for k in
                              ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                               "cache_read_input_tokens")},
                }
            last_err = (p.stderr or p.stdout)[:300]
            time.sleep(2 * (attempt + 1))
        raise ExtractionError(f"claude -p failed after 3 attempts: {last_err}")
