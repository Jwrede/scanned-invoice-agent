import json

import pytest

from scanned_invoice import measure


def test_compare_counts_wrong_critical_field():
    truth = {"invoice_number": "471102", "grand_total": "529.87", "lines": []}
    got = {"invoice_number": "47I102", "grand_total": "529.87", "lines": []}
    c = measure.compare(truth, got)
    assert c["fields"]["invoice_number"] == "wrong"
    assert c["critical_ok"] is False


def test_replay_reproduces_committed_results(root, tmp_path):
    if not (root / "recordings").exists():
        pytest.skip("no recordings")
    s = measure.run(root / "data/corpus", root / "scans", root / "recordings", "replay", tmp_path)
    committed = json.loads((root / "results/summary.json").read_text())
    assert s == committed
    for prof in ("clean", "office", "fax"):
        assert (tmp_path / f"{prof}.jsonl").read_text() == (root / f"results/{prof}.jsonl").read_text()
