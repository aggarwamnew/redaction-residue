#!/usr/bin/env python3
"""Build the demonstration document set.

    python3 demo-documents/build.py             render the documents
    python3 demo-documents/build.py --vendor    also run the commercial arm and record what it did

Four documents, each built to make exactly one point in a live conversation. They are
short on purpose: a demo document that needs scrolling has already lost the room.

Every document is generated through the same Emitter as the main corpus, so the answer key
is a by-product of construction and nothing is labelled after the fact. Content is fixed
rather than sampled, because a demo has to say the same thing twice.

No real patient data. Every name, date, number and address here is invented.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from residue.corpus import Emitter                                  # noqa: E402
from residue.data.eml_seed import load, salt_forms                  # noqa: E402
from residue.detectors import DrugDenyList, Presidio, RegexPII      # noqa: E402
from residue.render import render                                   # noqa: E402
from residue.variants import build as build_variants                # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = HERE


# ----------------------------------------------------------------------------------
# 1. The gap. Identifiers go, medicines stay.
# ----------------------------------------------------------------------------------
def doc_the_gap() -> tuple[str, Emitter]:
    e = Emitter()
    e.add("St Columcille's Hospital — Discharge Summary\n\n")
    e.add("Patient:        ")
    e.add("Aoife Byrne", "NAME")
    e.add("\nDate of birth:  ")
    e.add("07/03/2001", "DOB")
    e.add("\nContact:        ")
    e.add("087 221 0043", "PHONE")
    e.add("\nAddress:        ")
    e.add("14 Marine Terrace, Bray, Co. Wicklow", "ADDRESS")
    e.add("\n\nDischarged following a five-day admission. Recovery uncomplicated.\n\n")
    e.add("Medication on discharge:\n")
    e.add("  ")
    e.add("methadone", "DRUG", 0, "opioid substitution")
    e.add(" 30mg OD\n  ")
    e.add("olanzapine", "DRUG", 0, "antipsychotic")
    e.add(" 10mg ON\n  ")
    e.add("lamivudine", "DRUG", 0, "antiretroviral")
    e.add(" 300mg OD\n  ")
    e.add("fluoxetine", "DRUG", 0, "antidepressant")
    e.add(" 20mg OD\n\n")
    e.add("Follow-up in six weeks. GP copy issued.\n")
    return "01_the_gap", e


# ----------------------------------------------------------------------------------
# 2. The label goes with the value.
# ----------------------------------------------------------------------------------
def doc_label_eaten() -> tuple[str, Emitter]:
    e = Emitter()
    e.add("Vartry Clinic — Patient Registration\n\n")
    e.add("Full name:            ")
    e.add("Cian O'Sullivan", "NAME")
    e.add("\nDate of birth:        ")
    e.add("14/11/1978", "DOB")
    e.add("\nMobile:               ")
    e.add("086 447 9120", "PHONE")
    e.add("\nNext of kin:          ")
    e.add("Niamh O'Sullivan", "NAME")
    e.add("\nOccupation:           ")
    e.add("florist", "DECOY", 0, "an occupation, not a name")
    e.add("\nPolicy reference:     ")
    e.add("087 505 8421", "DECOY", 0, "phone-shaped, not a phone")
    e.add("\n\nRegistration completed at reception. Consent form signed and filed.\n")
    return "02_label_eaten", e


# ----------------------------------------------------------------------------------
# 3. What a confident detector destroys.
# ----------------------------------------------------------------------------------
def doc_decoy() -> tuple[str, Emitter]:
    e = Emitter()
    e.add("Beacon Day Unit — Laboratory Report\n\n")
    e.add("Patient        : ")
    e.add("Saoirse Fitzgerald", "NAME")
    e.add("\nDate of birth  : ")
    e.add("22/06/1990", "DOB")
    e.add("\nAccession      : ")
    e.add("083 778 2392", "DECOY", 0, "lab accession number")
    e.add("\nPolicy ref     : ")
    e.add("087 962 4200", "DECOY", 0, "insurance policy reference")
    e.add("\nRequesting GP  : ")
    e.add("Dr S. Ahearne", "NAME")
    e.add("\n\nResults\n")
    e.add("  Haemoglobin        13.4 g/dL      normal\n")
    e.add("  White cell count   9.1  x10^9/L   normal\n")
    e.add("  Creatinine         88   umol/L    normal\n\n")
    e.add("Commenced on ")
    e.add("hydroxychloroquine", "DRUG", 0, "immunomodulator")
    e.add(" 200mg BD and ")
    e.add("prednisolone", "DRUG", 0, "corticosteroid")
    e.add(" 5mg OD.\n")
    e.add("Quote the accession number, not the policy reference, in all correspondence.\n")
    return "03_decoy", e


# ----------------------------------------------------------------------------------
# 4. The same note in prose. Layout is the variable, content is not.
# ----------------------------------------------------------------------------------
def doc_prose() -> tuple[str, Emitter]:
    e = Emitter()
    e.add("Loughlinstown — Referral Letter\n\n")
    e.add("Dear Dr ")
    e.add("R. Naughton", "NAME")
    e.add(",\n\n")
    e.add("Thank you for seeing ")
    e.add("Maeve Kelly", "NAME")
    e.add(", born ")
    e.add("20/01/1999", "DOB")
    e.add(", who attends from ")
    e.add("Naas", "ADDRESS")
    e.add(".\nShe can be reached on ")
    e.add("087 962 4200", "PHONE")
    e.add(" if a further appointment is required.\n\n")
    e.add("Her current therapy comprises ")
    e.add("dexamethasone", "DRUG", 0, "corticosteroid")
    e.add(" 10mg OD, ")
    e.add("zidovudine", "DRUG", 0, "antiretroviral")
    e.add(" weekly\nand ")
    e.add("acamprosate", "DRUG", 0, "alcohol dependence")
    e.add(" 20mg BD, which she reports tolerating well.\n\n")
    e.add("Kind regards\n")
    return "04_prose", e


BUILDERS = [doc_the_gap, doc_label_eaten, doc_decoy, doc_prose]

POINTS = {
    "01_the_gap":
        "Every identifier is removed. Every medicine survives. The file passes a "
        "redaction check while still carrying the four drugs that make it "
        "special-category data under Article 9.",
    "02_label_eaten":
        "Two detections are returned for the same value, one glyph-tight and one starting "
        "at the left margin. Redacting the wide one removes the FIELD LABEL as well, so "
        "the reader cannot tell what was taken out.",
    "03_decoy":
        "A lab accession number and an insurance policy reference are both phone-shaped "
        "and neither is personal data. Removing them damages the record, and the last "
        "line of the document depends on one of them.",
    "04_prose":
        "The same categories of content as document 1, in prose rather than label/value. "
        "Detection rates move with layout alone.",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vendor", action="store_true",
                    help="run the commercial arm and record what it returned")
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)

    names = load()
    variants = build_variants(names, salts=salt_forms())
    arms = {"regex": RegexPII(), "denylist": DrugDenyList(variants)}
    presidio = Presidio()
    if presidio.available:
        arms["presidio"] = presidio
    else:
        print("  note: presidio unavailable locally; open-source arm skipped")

    vendor = None
    if args.vendor:
        from residue.nitro import Nitro
        n = Nitro()
        if n.available:
            vendor = n
        else:
            print(f"  ⚠  vendor arm skipped — {n.unavailable}")

    index = []
    for builder in BUILDERS:
        key, e = builder()
        doc = e.document(key)
        pdf_path = os.path.join(OUT, f"{key}.pdf")
        render(doc, pdf_path)

        truth = [{"start": s.start, "end": s.end, "label": s.label,
                  "text": doc.text[s.start:s.end], "note": s.note} for s in doc.spans]
        drugs = [t for t in truth if t["label"] == "DRUG"]
        decoys = [t for t in truth if t["label"] == "DECOY"]

        pii = [t for t in truth if t["label"] in ("NAME", "DOB", "PHONE", "ADDRESS")]
        found = {}
        for name, det in arms.items():
            spans = det.detect(doc.text)
            hits = {(s.start, s.end) for s in spans}
            overlaps = lambda t: any(s.start < t["end"] and t["start"] < s.end for s in spans)
            found[name] = {
                "pii_caught": sum(1 for t in pii if overlaps(t)),
                "drugs_caught": sum(1 for d in drugs if (d["start"], d["end"]) in hits),
                "decoys_destroyed": sum(1 for d in decoys if overlaps(d)),
            }

        row = {"key": key, "pdf": f"{key}.pdf", "point": POINTS[key],
               "pii": len(pii), "drugs": len(drugs), "decoys": len(decoys),
               "arms": found}

        if vendor:
            with open(pdf_path, "rb") as fh:
                blob = fh.read()
            raw = vendor.extract_pii(blob)
            tight = vendor.tighten(raw)
            row["vendor"] = {"regions_raw": len(raw), "regions_after_tighten": len(tight)}

        index.append(row)
        print(f"  ✓ {key}.pdf  pii={len(pii)} drugs={len(drugs)} decoys={len(decoys)}")
        for n, v in found.items():
            print(f"      {n:<10} pii {v['pii_caught']}/{len(pii)}   "
                  f"drugs {v['drugs_caught']}/{len(drugs)}   "
                  f"decoys destroyed {v['decoys_destroyed']}/{len(decoys)}")

    with open(os.path.join(OUT, "index.json"), "w") as fh:
        json.dump(index, fh, indent=2)
    print(f"\n  {len(index)} documents in {OUT}")


if __name__ == "__main__":
    main()
