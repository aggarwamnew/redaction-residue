#!/usr/bin/env python3
"""Precompute the bundled samples the demo ships with.

    python3 service/build_samples.py            local arms only
    python3 service/build_samples.py --vendor   include the commercial arm

Two reasons the bundled samples carry precomputed results rather than being scored live.

**Cost.** The commercial endpoint is metered with no free tier. A public page that calls
it per visitor is an open invoice, so its output is computed once, here, and shipped as a
fixed artifact.

**Framing.** A live scoreboard against a named commercial product would make this an
audit. A precomputed sample demonstrates the composition, which is the actual claim:
a detector built for identifiers, plus a layer for the health data its ontology has no
reason to cover, together leave less behind than either alone.

The arm is labelled **Nitro** in the demo, which is Mohit's call and consistent with this
project's rule that an adapter gets named once it ships. The JSON key stays `commercial`
on purpose: it is the schema, and keeping it vendor-neutral means a second adapter can be
added without breaking every sample file or the front end that reads them.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from residue.boxes import locate                                    # noqa: E402
from residue.corpus import build as build_corpus                    # noqa: E402
from residue.data.eml_seed import load, salt_forms                  # noqa: E402
from residue.detectors import DrugDenyList, Presidio, RegexPII      # noqa: E402
from residue.detectors.fuzzy import FuzzyDrugs                      # noqa: E402
from residue.render import render                                   # noqa: E402
from residue.templates import ALL                                   # noqa: E402
from residue.variants import build as build_variants                # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "static", "samples")

TITLES = {
    "discharge_summary": "Discharge summary",
    "referral_letter": "Referral letter",
    "lab_report": "Laboratory report",
}
BLURB = {
    "discharge_summary": "Label and value on every line. The easy layout.",
    "referral_letter": "Entities inside running prose, with no label to anchor on.",
    "lab_report": "Values in a column, beside a decoy accession number.",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vendor", action="store_true")
    args = ap.parse_args()

    names = load()
    variants = build_variants(names, salts=salt_forms())
    docs = build_corpus(variants, n=3, templates=ALL)

    arms = {
        "regex": RegexPII(),
        "denylist": DrugDenyList(variants),
        "fuzzy": FuzzyDrugs(variants, distance=1, phonetic=True),
    }
    presidio = Presidio()
    if presidio.available:
        arms["presidio"] = presidio

    vendor = None
    if args.vendor:
        from residue.nitro import Nitro
        n = Nitro()
        if n.available:
            vendor = n
        else:
            print(f"  ⚠  vendor arm skipped — {n.unavailable}")

    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)

    manifest = []
    for doc in docs:
        key = doc.template
        pdf_path = os.path.join(OUT, f"{key}.pdf")
        render(doc, pdf_path)

        truth = [
            {"start": s.start, "end": s.end, "label": s.label, "tier": s.tier,
             "text": doc.text[s.start:s.end], "note": s.note}
            for s in doc.spans
        ]

        spans = {
            name: [{"start": s.start, "end": s.end, "label": s.label}
                   for s in det.detect(doc.text)]
            for name, det in arms.items()
        }

        # Per-arm rectangles, resolved server-side.
        #
        # Offsets alone are not enough for a bundled sample. PDF.js does its own text
        # extraction in the browser, joining items by its own rules, and those offsets do
        # not correspond to the ones computed here. Shipping offsets would draw every
        # overlay in a plausible but wrong place, which on a page about redaction is the
        # worst available bug.
        #
        # An UPLOADED document is the opposite case and needs no boxes: there the offsets
        # come back from the service against text the browser itself produced, so they
        # align by construction.
        boxes = {
            name: [
                {"page": b.page, "rects": [list(r) for r in b.rects]}
                for b in locate(pdf_path, doc, spans=det.detect(doc.text)).boxed
            ]
            for name, det in arms.items()
        }
        if vendor:
            with open(pdf_path, "rb") as fh:
                blob = fh.read()
            tight = vendor.tighten(vendor.extract_pii(blob))
            # Rectangles in PDF points, which is what the viewer can scale directly.
            boxes["commercial"] = [
                {"page": b.page, "rect": list(b.rect), "kind": b.kind}
                for b in tight
            ]

        # Truth rectangles, so the viewer can show what SHOULD have gone even when an
        # arm found nothing there.
        loc = locate(pdf_path, doc)
        truth_boxes = [
            {"start": b.span.start, "end": b.span.end, "label": b.span.label,
             "page": b.page, "rects": [list(r) for r in b.rects]}
            for b in loc.boxed
        ]

        sample = {
            "id": key,
            "title": TITLES.get(key, key),
            "blurb": BLURB.get(key, ""),
            "pdf": f"samples/{key}.pdf",
            "text": doc.text,
            "truth": truth,
            "truthBoxes": truth_boxes,
            "spans": spans,
            "boxes": boxes,
        }
        with open(os.path.join(OUT, f"{key}.json"), "w") as fh:
            json.dump(sample, fh, indent=1)

        manifest.append({"id": key, "title": sample["title"], "blurb": sample["blurb"],
                         "json": f"samples/{key}.json"})
        commercial = boxes.get("commercial")
        print(f"  {key:20} {len(truth)} truth spans, arms: {sorted(spans)}"
              + (f" + commercial ({len(commercial)} boxes)" if commercial else ""))

    with open(os.path.join(OUT, "manifest.json"), "w") as fh:
        json.dump({"samples": manifest, "hasCommercial": bool(vendor)}, fh, indent=1)
    print(f"\n  wrote {len(manifest)} samples to {OUT}")


if __name__ == "__main__":
    main()
