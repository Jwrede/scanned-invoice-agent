import shutil

import pytest
from PIL import Image

from scanned_invoice import scan

pytestmark = pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="needs poppler-utils")


def test_profiles_size_mode_and_determinism(root, tmp_path):
    pdf = root / "data/corpus/EN16931_Einfach.pdf"
    sizes = {}
    for prof in scan.PROFILES:
        a = scan.scan_pdf(pdf, prof, tmp_path / prof / "a")
        b = scan.scan_pdf(pdf, prof, tmp_path / prof / "b")
        assert len(a) == 2
        assert [p.read_bytes() for p in a] == [p.read_bytes() for p in b], "same input must give same bytes"
        img = Image.open(a[0])
        sizes[prof] = img.size
        if prof == "fax":
            assert img.mode == "1"
        if prof == "office":
            assert a[0].suffix == ".jpg"
    # A4 width: 150 dpi ~ 1240 px, 100 dpi ~ 827 px
    assert 1200 < sizes["clean"][0] < 1280
    assert 1200 < sizes["office"][0] < 1280
    assert 800 < sizes["fax"][0] < 850


def test_degradation_changes_pixels(root, tmp_path):
    pdf = root / "data/corpus/EN16931_Einfach.pdf"
    clean = Image.open(scan.scan_pdf(pdf, "clean", tmp_path / "c")[0])
    office = Image.open(scan.scan_pdf(pdf, "office", tmp_path / "o")[0]).convert("L")
    assert abs(clean.size[0] - office.size[0]) <= 2
    # gray paper: the brightest pixels of the office scan are darker than white paper
    assert sorted(office.getdata())[len(office.getdata()) // 2] < 245


def test_unknown_profile():
    with pytest.raises(ValueError):
        scan.degrade(Image.new("L", (10, 10)), "photo", None, 150)


def test_pages_of_orders_numerically(tmp_path):
    for n in (1, 2, 10):
        (tmp_path / f"inv-{n}.png").write_bytes(b"x")
    (tmp_path / "inv-x-1.png").write_bytes(b"x")  # another invoice whose name starts with "inv-"
    assert [p.name for p in scan.pages_of(tmp_path, "inv")] == ["inv-1.png", "inv-2.png", "inv-10.png"]


def test_committed_scans_cover_corpus(root):
    from scanned_invoice import measure
    for p in measure.corpus(root / "data/corpus"):
        for prof in scan.PROFILES:
            assert scan.pages_of(root / "scans" / prof, p.stem), f"{prof}/{p.stem} missing"
