"""Turn a PDF invoice into page images that look like a paper invoice after scanning.

Rendering uses poppler's pdftoppm. The degradation is plain Pillow with a seeded random generator, so
the same PDF, profile and Pillow version give the same bytes. The images used in the measurement are
committed under scans/ because rasterizers and Pillow versions differ between machines.

Profiles:
  clean   150 dpi grayscale PNG, no degradation (upper bound: a perfect scan)
  office  rendered at 200 dpi, skewed by up to 1.5 degrees, gray paper, noise, slight blur,
          150 dpi JPEG quality 50 (a typical multifunction office scanner, mail room setting)
  fax     rendered at 200 dpi, skewed by up to 2.5 degrees, 100 dpi, speckles, 1 bit black/white
          (fax or a bad copy of a copy)
"""

from __future__ import annotations

import hashlib
import random
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

PROFILES = ("clean", "office", "fax")


def render(pdf: str | Path, dpi: int) -> list[Image.Image]:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-png", str(pdf), f"{tmp}/p"],
                       check=True, timeout=120, capture_output=True)
        pages = sorted(Path(tmp).glob("p-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
        return [Image.open(p).convert("L").copy() for p in pages]


def _rng(name: str, profile: str, page: int) -> random.Random:
    seed = int(hashlib.sha256(f"{name}|{profile}|{page}".encode()).hexdigest()[:16], 16)
    return random.Random(seed)


def _noise(size: tuple[int, int], rng: random.Random, amplitude: int) -> Image.Image:
    """Uniform noise in [0, 2*amplitude], to be added with offset -amplitude."""
    raw = rng.randbytes(size[0] * size[1])
    img = Image.frombytes("L", size, raw)
    return img.point(lambda v: v * 2 * amplitude // 255)


def _skew(img: Image.Image, rng: random.Random, max_deg: float, fill: int) -> Image.Image:
    angle = rng.uniform(-max_deg, max_deg)
    return img.rotate(angle, resample=Image.BILINEAR, expand=False, fillcolor=fill)


def degrade(img: Image.Image, profile: str, rng: random.Random, src_dpi: int) -> Image.Image:
    if profile == "clean":
        return img
    if profile == "office":
        img = img.point(lambda v: 40 + v * 190 // 255)  # gray paper, weaker black
        img = _skew(img, rng, 1.5, fill=230)
        img = img.filter(ImageFilter.GaussianBlur(0.7))
        img = ImageChops.add(img, _noise(img.size, rng, 18), scale=1.0, offset=-18)
        w, h = img.size
        return img.resize((w * 150 // src_dpi, h * 150 // src_dpi), Image.BILINEAR)
    if profile == "fax":
        img = _skew(img, rng, 2.5, fill=255)
        w, h = img.size
        img = img.resize((w * 100 // src_dpi, h * 100 // src_dpi), Image.BILINEAR)
        img = ImageChops.add(img, _noise(img.size, rng, 40), scale=1.0, offset=-40)
        # Speckles: about 0.2 % of the pixels flip to black.
        speck = Image.frombytes("L", img.size, rng.randbytes(img.size[0] * img.size[1]))
        speck = speck.point(lambda v: 0 if v < 1 else 255)
        img = ImageChops.darker(img, speck)
        return img.point(lambda v: 255 if v > 150 else 0).convert("1")
    raise ValueError(f"unknown profile {profile!r}, expected one of {PROFILES}")


def scan_pdf(pdf: str | Path, profile: str, out_dir: str | Path) -> list[Path]:
    """Write one image per page to out_dir/<stem>-<page>.<png|jpg> and return the paths."""
    pdf = Path(pdf)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    src_dpi = 150 if profile == "clean" else 200
    paths = []
    for i, page in enumerate(render(pdf, src_dpi), start=1):
        img = degrade(page, profile, _rng(pdf.stem, profile, i), src_dpi)
        if profile == "office":
            path = out_dir / f"{pdf.stem}-{i}.jpg"
            img.save(path, "JPEG", quality=50)
        else:
            path = out_dir / f"{pdf.stem}-{i}.png"
            img.save(path, "PNG", optimize=True)
        paths.append(path)
    return paths


def pages_of(scan_dir: str | Path, stem: str) -> list[Path]:
    """Page images of one invoice in page order."""
    found = [p for p in Path(scan_dir).glob(f"{stem}-*") if p.suffix in (".png", ".jpg")
             and p.stem[len(stem) + 1:].isdigit()]
    return sorted(found, key=lambda p: int(p.stem[len(stem) + 1:]))
