#!/usr/bin/env python3
"""Slice 2 and 3: does the finding survive contact with a document?

    python3 run_documents.py                 local arms, born-digital PDFs
    python3 run_documents.py --raster        the scanned case, skewed and speckled
    python3 run_documents.py --vendor        include the metered document API
    python3 run_documents.py --docs 12

Slice 1 asked whether a detector reported a span. This asks whether the text is still in
the file after redaction, which is the question a data controller actually has.

⚠️ The vendor arm is **opt-in and metered**: one call per document, no free tier. It
prints the number of billable calls before making any, and every response is cached on
disk, so a second run of the same corpus costs nothing.
"""

import argparse
import shutil
import tempfile
from collections import Counter

from residue.corpus import build as build_corpus
from residue.data.eml_seed import load, salt_forms
from residue.detectors import Composite as TextComposite, DrugDenyList, Presidio, RegexPII
from residue.docscore import BoxArm, Composite, TextArm, score_documents
from residue.templates import ALL
from residue.variants import HELD_OUT_FROM, build as build_variants

TIERS = {0: "canon", 1: "case", 2: "ortho", 3: "typo", 4: "abbrev", 5: "salt", 6: "compnt"}
LABELS = ["NAME", "DOB", "PHONE"]


def pct(v):
    return "      —" if v is None else f"{v * 100:>6.0f}%"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=30)
    ap.add_argument("--vendor", action="store_true", help="include the metered API arm")
    ap.add_argument("--raster", action="store_true", help="rasterise: the scanned case")
    args = ap.parse_args()

    # A rasterised page has no text layer, so `_extractable` finds nothing and every
    # span scores as successfully removed. That is a fabricated 100%, in the direction
    # that flatters. Raster mode is only meaningful once OCR has restored a text layer,
    # so it is refused rather than silently wrong.
    if args.raster and not args.vendor:
        ap.error("--raster needs an OCR step to restore a text layer, which currently "
                 "comes from the vendor. Re-run with --vendor, or drop --raster.")

    names = load()
    variants = build_variants(names, salts=salt_forms())
    docs = build_corpus(variants, n=args.docs, templates=ALL)

    drugs = DrugDenyList(variants)
    presidio = Presidio()

    arms = [
        TextArm(RegexPII(), "regex"),
        Composite("regex + denylist", [TextArm(RegexPII()), TextArm(drugs)]),
    ]
    if presidio.available:
        arms += [
            TextArm(presidio, "presidio"),
            Composite("presidio + denylist", [TextArm(presidio), TextArm(drugs)]),
        ]

    if args.vendor:
        from residue.nitro import Nitro
        n = Nitro()
        if not n.available:
            print(f"\n  ⚠  vendor arm skipped — {n.unavailable}\n")
        else:
            print(f"\n  ⚠  vendor arm enabled: up to {len(docs)} billable calls "
                  f"(cached responses are free). Ctrl-C within 3s to abort.")
            import time
            time.sleep(3)
            vendor = BoxArm(
                lambda blob: [(b.page, b.rect) for b in Nitro.tighten(n.extract_pii(blob))],
                "vendor",
            )
            arms += [vendor, Composite("vendor + denylist", [vendor, TextArm(drugs)])]

    by_template = Counter(d.template for d in docs)
    tally = Counter(s.tier for d in docs for s in d.truth() if s.label == "DRUG")
    print(f"\ncorpus      {len(docs)} documents · "
          + " · ".join(f"{k} {v}" for k, v in sorted(by_template.items())))
    print(f"deny list   {len(drugs.terms)} terms, tiers < {HELD_OUT_FROM}")
    print("drug spans  " + "  ".join(f"{TIERS[t]}:{n_}" for t, n_ in sorted(tally.items())))
    print("mode        " + ("RASTERISED — 200dpi, 0.4 deg skew, speckle, no text layer"
                            if args.raster else "born-digital PDF"))

    work = tempfile.mkdtemp(prefix="residue_docs_")
    try:
        results = [score_documents(a, docs, work) for a in arms]
    finally:
        shutil.rmtree(work, ignore_errors=True)

    w = max(len(r.detector) for r in results) + 2
    print("\nMEDICATION STILL EXTRACTABLE AFTER REDACTION — recall by surface form")
    print(f"{'arm':<{w}}" + "".join(f"{TIERS[t]:>7}" for t in sorted(TIERS)) + f"{'all':>7}")
    print("-" * (w + 7 * len(TIERS) + 7))
    for r in results:
        print(f"{r.detector:<{w}}"
              + "".join(pct(r.tier_recall(t)) for t in sorted(TIERS))
              + pct(r.label_recall("DRUG")))

    print("\nCLASSICAL PII — removed from the file, plus decoys wrongly destroyed")
    print(f"{'arm':<{w}}" + "".join(f"{l:>7}" for l in LABELS) + f"{'over-red':>10}")
    print("-" * (w + 7 * len(LABELS) + 10))
    for r in results:
        print(f"{r.detector:<{w}}"
              + "".join(f"{pct(r.label_recall(l)):>7}" for l in LABELS)
              + f"{r.over_redaction * 100:>9.0f}%")

    best = max(results, key=lambda r: r.label_recall("DRUG") or 0)
    residual = Counter(s.note.split("/")[1] for s in best.missed if s.label == "DRUG")
    print(f"\nRESIDUAL — medication recoverable from the finished file ({best.detector})")
    for prov, n_ in residual.most_common():
        print(f"  {n_:>4}  {prov}")
    if not residual:
        print("  none")
    print()


if __name__ == "__main__":
    main()
