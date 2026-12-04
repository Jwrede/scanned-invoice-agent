import json

import pytest

from scanned_invoice import agent


def _pages(tmp_path):
    p = tmp_path / "inv-1.png"
    p.write_bytes(b"page one")
    return [p]


def test_replay_without_recording_fails(tmp_path):
    ex = agent.Extractor("haiku", tmp_path / "rec", mode="replay")
    with pytest.raises(agent.ExtractionError, match="no recording"):
        ex.extract("inv", _pages(tmp_path), "office")


def test_replay_uses_matching_recording_and_rejects_changed_image(tmp_path):
    pages = _pages(tmp_path)
    rec_dir = tmp_path / "rec" / "haiku" / "office"
    rec_dir.mkdir(parents=True)
    key = agent.image_key(pages, "haiku", None)
    (rec_dir / "inv.json").write_text(json.dumps({"key": key, "output": {"invoice_number": "1"}, "cost_usd": 0}))
    ex = agent.Extractor("haiku", tmp_path / "rec", mode="replay")
    assert ex.extract("inv", pages, "office")["output"]["invoice_number"] == "1"
    pages[0].write_bytes(b"page one, rescanned")
    with pytest.raises(agent.ExtractionError, match="key mismatch"):
        ex.extract("inv", pages, "office")


def test_key_depends_on_model_and_page_order(tmp_path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    assert agent.image_key([a, b], "haiku", None) != agent.image_key([b, a], "haiku", None)
    assert agent.image_key([a], "haiku", None) != agent.image_key([a], "sonnet", None)


def test_every_header_field_is_required_in_schema():
    from scanned_invoice.model import HEADER_FIELDS
    assert set(HEADER_FIELDS) <= set(agent.SCHEMA["required"])
    assert "uncertain_fields" in agent.SCHEMA["required"]
