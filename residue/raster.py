"""The scanned-document case: rasterise, skew, add noise, and move the truth with it.

A born-digital PDF carries its text, so extraction is exact and a detector gets a clean
string to work with. Real clinical documents are frequently scans, where the text layer
is whatever OCR reconstructed, and that is a different problem: characters are wrong
rather than merely unusual, so the surface-form tiers this project measures get an extra
source of corruption on top.

**The part that needs care is the answer key.** Rotating the page moves every glyph, so
truth boxes derived from the upright document are simply wrong on the skewed one.
Re-deriving them from the raster is not available either, because the raster has no text
layer, and deriving them from the OCR output would make the answer key depend on the
system under test. So the boxes are transformed by the same rotation that was applied to
the page, which keeps ground truth independent of anything being measured.

⚠️ **Stated rather than hidden: a rotated rectangle is not axis-aligned, and this returns
its axis-aligned bounding box.** That is larger than the true region, and the excess
grows with the angle and with how flat the box is.

Measured at the default 0.4 degrees: **3.5% to 5.5% of area**, worst on wide short boxes
like a name on one line, which is under a point in absolute height. A detector scored
against it therefore gets a marginally easier target, so the number is quoted here rather
than described as negligible. The alternative is polygon truth throughout, which is a
much larger change for an error smaller than the OCR noise it sits beside.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .render import PAGE_H, PAGE_W, Unavailable, _fitz

Rect = tuple[float, float, float, float]


def _pil():
    try:
        from PIL import Image
        return Image
    except Exception as exc:                  # noqa: BLE001
        raise Unavailable(f"Pillow not importable ({exc}). pip install pillow") from None


@dataclass(frozen=True)
class Skew:
    """The transform applied, kept so the answer key can be moved to match."""
    degrees: float
    page_w: float
    page_h: float

    def apply(self, r: Rect) -> Rect:
        """Rotate a rectangle about the page centre, return its bounding box."""
        if not self.degrees:
            return r
        th = math.radians(self.degrees)
        cx, cy = self.page_w / 2, self.page_h / 2
        cos, sin = math.cos(th), math.sin(th)
        pts = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
        moved = []
        for x, y in pts:
            dx, dy = x - cx, y - cy
            moved.append((cx + dx * cos - dy * sin, cy + dx * sin + dy * cos))
        xs = [p[0] for p in moved]
        ys = [p[1] for p in moved]
        return (min(xs), min(ys), max(xs), max(ys))


def rasterise(pdf_in: str, pdf_out: str, dpi: int = 200,
              degrees: float = 0.4, noise: float = 0.015,
              seed: int = 5) -> Skew:
    """Render to an image, skew it, speckle it, and wrap it back into a PDF.

    Comes back as a PDF rather than a PNG because that is what a document API accepts,
    and because the point of this variant is to run the same pipeline over a page that
    happens to have no text layer.

    The page keeps its original point dimensions, so coordinates stay comparable with
    the upright version and only the rotation has to be undone. Deterministic: the noise
    is seeded, for the same reason everything else here is.
    """
    fitz = _fitz()
    Image = _pil()
    import random

    src = fitz.open(pdf_in)
    page = src[0]
    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    src.close()

    if degrees:
        # expand=False keeps the canvas, so the page geometry is unchanged and the
        # rotation is the only thing the answer key has to account for.
        img = img.rotate(-degrees, resample=Image.BILINEAR,
                         fillcolor=(255, 255, 255), expand=False)

    if noise:
        rng = random.Random(seed)
        px = img.load()
        n = int(img.width * img.height * noise)
        for _ in range(n):
            x, y = rng.randrange(img.width), rng.randrange(img.height)
            v = rng.randrange(90, 190)
            px[x, y] = (v, v, v)

    tmp = pdf_out + ".png"
    img.save(tmp)

    out = fitz.open()
    p = out.new_page(width=PAGE_W, height=PAGE_H)
    p.insert_image(fitz.Rect(0, 0, PAGE_W, PAGE_H), filename=tmp)
    out.set_metadata({"producer": "redaction-residue", "creator": "redaction-residue",
                      "creationDate": "D:20000101000000Z",
                      "modDate": "D:20000101000000Z"})
    try:
        out.xref_set_key(-1, "ID", "[<00000000000000000000000000000000>"
                                   "<00000000000000000000000000000000>]")
    except Exception:                         # noqa: BLE001
        pass
    out.save(pdf_out, no_new_id=True)
    out.close()

    import os
    os.remove(tmp)
    return Skew(degrees, PAGE_W, PAGE_H)


def has_text_layer(pdf: str) -> bool:
    """Whether anything is extractable. A raster page should answer False.

    Worth asserting rather than assuming: if rasterisation silently kept a text layer,
    the OCR arm would be measuring the original text and scoring beautifully for the
    wrong reason.
    """
    fitz = _fitz()
    d = fitz.open(pdf)
    text = "".join(p.get_text().strip() for p in d)
    d.close()
    return bool(text)
