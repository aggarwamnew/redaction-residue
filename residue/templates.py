"""Document templates.

Slice 1 measured one note layout. A redaction pipeline that only ever meets one layout
is not measured either, because layout is what document-mode detectors key on: a label
followed by a value on the same line is an easier target than the same value buried in a
sentence, and a value inside a table cell is different again.

Three shapes, chosen because they fail differently:

    discharge_summary   label/value pairs, one per line. The easy case, and slice 1's.
    referral_letter     entities inside running prose. No label to anchor on.
    lab_report          values in a column, with a decoy accession number beside them.

**The default corpus is unchanged.** `discharge_summary` is byte-identical to slice 1's
`clinical_note`, same seed, same rotation, so `run.py` still reproduces the published
table. Multi-template is opt-in via `--templates`. A published result that quietly moves
when the corpus is extended is worth less than the extension.

Every template goes through the same Emitter, so ground truth stays a by-product of
construction and nothing is labelled after the fact.
"""

from __future__ import annotations

import random

from .corpus import Document, Emitter
from .variants import Variant

FIRST = ["Aoife", "Cian", "Niamh", "Oisin", "Saoirse", "Padraig", "Roisin", "Fionn",
         "Maeve", "Diarmuid", "Sinead", "Eoin"]
LAST = ["Byrne", "Kelly", "O'Sullivan", "Walsh", "McCarthy", "Doyle", "Nolan",
        "Gallagher", "Brennan", "Fitzgerald", "Lynch", "Moran"]
TOWN = ["Bray", "Greystones", "Malahide", "Naas", "Swords", "Dundalk"]
TRADE = ["plumber", "electrician", "carpenter", "florist", "chef"]
DOSE = ["500mg TDS", "10mg OD", "weekly", "20mg BD"]

CONSULTANT = ["Dr M. Hourihane", "Dr S. Ahearne", "Dr P. Colgan", "Dr R. Naughton"]
CLINIC = ["St Columcille's", "Loughlinstown", "Vartry Clinic", "Beacon Day Unit"]

# Word-shaped decoys: ordinary vocabulary that a correct pipeline leaves alone.
#
# The existing decoy is a phone-shaped policy reference, which measures over-redaction by
# a naive identifier pattern. It cannot measure over-redaction by an APPROXIMATE matcher,
# whose failure mode is eating words rather than digit runs, so the phone decoy leaves
# that cost invisible.
#
# Deliberately NOT hand-picked as near-misses of drug names. Choosing words known to sit
# one edit from the deny list would manufacture the effect being measured. These are
# plausible contents of a clinical document, and which of them a fuzzy layer eats is the
# finding rather than the setup.
DECOY_WORDS = [
    "Ballinteer", "Kilmacud", "Rathfarnham", "Carrickmines", "Stillorgan",
    "Fitzwilliam", "Merrion", "Sandyford", "Clonskeagh", "Donnybrook",
    "supervisor", "receptionist", "physiotherapy", "occupational", "dietitian",
    "escalation", "attendance", "compliance", "discharge", "admission",
]


def _phone(rng: random.Random) -> str:
    return f"08{rng.randrange(3, 10)} {rng.randrange(100, 999)} {rng.randrange(1000, 9999)}"


def _dob(rng: random.Random) -> str:
    return (f"{rng.randrange(1, 28):02d}/{rng.randrange(1, 13):02d}/"
            f"{rng.randrange(1950, 2005)}")


def _name(rng: random.Random) -> str:
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def _word_decoys(e: Emitter, rng: random.Random, n: int, lead: str) -> None:
    """Append n word-shaped decoys. A correct pipeline leaves every one of them alone."""
    if n <= 0:
        return
    e.add(lead)
    for i in range(n):
        if i:
            e.add(", ")
        e.add(rng.choice(DECOY_WORDS), "DECOY", 3, "word_shaped")
    e.add("\n")


def discharge_summary(picked: list[Variant], rng: random.Random,
                      decoys: int = 0) -> Document:
    """Label/value pairs, one per line. Slice 1's layout, preserved exactly.

    Do not edit this without re-running slice 1 and updating the README figures. It is
    the corpus behind a published number.
    """
    e = Emitter()
    name = _name(rng)
    dob = _dob(rng)

    e.add("Patient:      ")
    e.add(name, "NAME", 1, "generated")
    e.add("\nDOB:          ")
    e.add(dob, "DOB", 1, "generated")
    e.add("\nContact:      ")
    e.add(_phone(rng), "PHONE", 1, "generated")

    e.add(f"\n\nHistory:      {rng.randrange(28, 71)}-year-old {rng.choice(TRADE)}, "
          f"sole trader in {rng.choice(TOWN)},\n              presented for review.")

    e.add("\n\nMedication:   ")
    for i, v in enumerate(picked):
        if i:
            e.add("\n              ")
        e.add(v.surface, "DRUG", v.tier, f"{v.canonical}/{v.provenance}")
        e.add(f" {rng.choice(DOSE)}")

    # A decoy: phone-shaped, not personal data. Removing it destroys the record.
    e.add("\n\nPolicy ref:   ")
    e.add(_phone(rng), "DECOY", 2, "phone_shaped_reference")
    e.add("\n")
    _word_decoys(e, rng, decoys, "Notes:        ")
    return e.document()


def referral_letter(picked: list[Variant], rng: random.Random,
                    decoys: int = 0) -> Document:
    """Entities inside running prose, with no label to anchor on.

    The discharge summary gives a detector `Patient:` immediately before the name. Here
    the name arrives mid-sentence, which is the case that separates a model from a
    pattern. The medication list is also prose rather than a column, so a detector
    keying on line structure has nothing to key on.
    """
    e = Emitter()
    name = _name(rng)

    e.add(f"{rng.choice(CLINIC)} Outpatients\n")
    e.add(f"Re: consultation of {rng.randrange(1, 28):02d}/{rng.randrange(1, 13):02d}/2026\n\n")
    e.add(f"Dear {rng.choice(CONSULTANT)},\n\n")

    e.add("Thank you for seeing ")
    e.add(name, "NAME", 1, "generated")
    e.add(", born ")
    e.add(_dob(rng), "DOB", 1, "generated")
    e.add(", who attends from ")
    e.add(f"{rng.choice(TOWN)}. ")
    e.add("The patient is a ")
    e.add(f"{rng.randrange(28, 71)}-year-old {rng.choice(TRADE)} and can be reached on ")
    e.add(_phone(rng), "PHONE", 1, "generated")
    e.add(" if a further appointment is required.\n\n")

    e.add("Current therapy comprises ")
    for i, v in enumerate(picked):
        if i:
            e.add(" and " if i == len(picked) - 1 else ", ")
        e.add(v.surface, "DRUG", v.tier, f"{v.canonical}/{v.provenance}")
        e.add(f" {rng.choice(DOSE)}")
    e.add(", which the patient reports tolerating well.\n\n")

    e.add("Our internal reference for this episode is ")
    e.add(_phone(rng), "DECOY", 2, "phone_shaped_reference")
    e.add(", quoted for correspondence.\n")
    _word_decoys(e, rng, decoys, "Copied to:    ")
    e.add("\nKind regards\n")
    return e.document()


def lab_report(picked: list[Variant], rng: random.Random,
               decoys: int = 0) -> Document:
    """Values in a column, beside a decoy accession number.

    Tabular layout is where over-redaction gets expensive: an accession number and a
    phone number are both digit runs in a column, and a detector aggressive enough to
    catch one eats the other. The specimen line exists to make that concrete.
    """
    e = Emitter()

    e.add("BIOCHEMISTRY REPORT\n")
    e.add("=" * 46 + "\n\n")
    e.add("Name        : ")
    e.add(_name(rng), "NAME", 1, "generated")
    e.add("\nD.O.B.      : ")
    e.add(_dob(rng), "DOB", 1, "generated")
    e.add("\nAccession   : ")
    e.add(_phone(rng), "DECOY", 2, "phone_shaped_accession")
    e.add("\nWard tel    : ")
    e.add(_phone(rng), "PHONE", 1, "generated")

    e.add("\n\nRESULT                    VALUE      REF RANGE\n")
    e.add("-" * 46 + "\n")
    e.add(f"Sodium                    {rng.randrange(133, 146)} mmol/L  135-145\n")
    e.add(f"Creatinine                {rng.randrange(60, 130)} umol/L  60-110\n")
    e.add(f"eGFR                      {rng.randrange(45, 120)}         >90\n")

    e.add("\nCONCURRENT MEDICATION\n")
    e.add("-" * 46 + "\n")
    for v in picked:
        e.add(v.surface, "DRUG", v.tier, f"{v.canonical}/{v.provenance}")
        e.add(f"  {rng.choice(DOSE)}\n")
    _word_decoys(e, rng, decoys, "\nRequested by: ")
    return e.document()


# Order matters: index 0 is the slice-1 default.
ALL = [discharge_summary, referral_letter, lab_report]
BY_NAME = {t.__name__: t for t in ALL}
