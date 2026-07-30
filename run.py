#!/usr/bin/env python3
"""Slice 1: does a standard PII detector leave medication in a clinical note?

    python3 run.py            run every available arm
    python3 run.py --sample   print one generated document with its answer key
"""

import argparse
from collections import Counter

from residue.data.eml_seed import load, salt_forms
from residue.variants import build as build_variants, HELD_OUT_FROM
from residue.corpus import build as build_corpus
from residue.detectors import Composite, DrugDenyList, Presidio, RegexPII
from residue.score import score

TIERS = {0: "canon", 1: "case", 2: "ortho", 3: "typo", 4: "abbrev",
         5: "salt", 6: "compnt"}
LABELS = ["NAME", "DOB", "PHONE"]


def pct(v: float | None) -> str:
    return "      —" if v is None else f"{v * 100:>6.0f}%"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=60)
    ap.add_argument("--sample", action="store_true")
    args = ap.parse_args()

    names = load()
    variants = build_variants(names, salts=salt_forms())
    docs = build_corpus(variants, n=args.docs)

    if args.sample:
        d = docs[0]
        print(d.text)
        print("-" * 62)
        for s in d.spans:
            print(f"  [{s.start:4d},{s.end:4d}] {s.label:6s} tier {s.tier}  "
                  f"{d.text[s.start:s.end]!r}  {s.note}")
        return

    drugs = DrugDenyList(variants)
    presidio = Presidio()

    arms = [RegexPII(), Composite("regex + denylist", [RegexPII(), drugs])]
    if presidio.available:
        arms += [presidio, Composite("presidio + denylist", [presidio, drugs])]

    tally = Counter(s.tier for d in docs for s in d.truth() if s.label == "DRUG")
    print(f"\ncorpus      {len(docs)} synthetic notes · {len(names)} canonical names · "
          f"{len(variants)} surface forms")
    print(f"deny list   {len(drugs.terms)} terms, tiers < {HELD_OUT_FROM}, minus {len(drugs.excluded)} that collide with held-out forms")
    print("drug spans  " + "  ".join(f"{TIERS[t]}:{n}" for t, n in sorted(tally.items())))
    if not presidio.available:
        print(f"\n  ⚠  presidio arm skipped — {presidio.unavailable}")
        print("     pip install presidio-analyzer && python -m spacy download en_core_web_lg")

    results = [score(a, docs) for a in arms]
    w = max(len(r.detector) for r in results) + 2

    print("\nMEDICATION — recall by surface-form difficulty")
    print(f"{'arm':<{w}}" + "".join(f"{TIERS[t]:>7}" for t in sorted(TIERS)) + f"{'all':>7}")
    print("-" * (w + 7 * len(TIERS) + 7))
    for r in results:
        print(f"{r.detector:<{w}}"
              + "".join(pct(r.tier_recall(t)) for t in sorted(TIERS))
              + pct(r.label_recall("DRUG")))

    print("\nCLASSICAL PII — recall by type, plus decoys wrongly removed")
    print(f"{'arm':<{w}}" + "".join(f"{l:>7}" for l in LABELS) + f"{'over-red':>10}")
    print("-" * (w + 7 * len(LABELS) + 10))
    for r in results:
        print(f"{r.detector:<{w}}"
              + "".join(f"{pct(r.label_recall(l)):>7}" for l in LABELS)
              + f"{r.over_redaction * 100:>9.0f}%")

    best = max(results, key=lambda r: r.label_recall("DRUG") or 0)
    residual = Counter(s.note.split("/")[1] for s in best.missed if s.label == "DRUG")
    print(f"\nRESIDUAL — medication still missed by the best arm ({best.detector})")
    for prov, n in residual.most_common():
        print(f"  {n:>4}  {prov}")
    if not residual:
        print("  none")
    print()


if __name__ == "__main__":
    main()
