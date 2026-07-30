"""Reference set of medication names.

Two sources, in order of preference:

1. `who_eml_24.txt` — the WHO Model List of Essential Medicines, 24th list (Sept 2025),
   645 entries extracted from the electronic EML at https://list.essentialmeds.org/.
   **Licence: CC BY-NC-SA 3.0 IGO.** The tool is permissively licensed; this bundled
   reference data is not, and any commercial use has to source its own list. RxNorm from
   the US NLM is the usual answer there, and `load(path=...)` takes any newline file.

2. `SEED` — a hand-assembled subset, used only when the file is absent so tests still run.

The published list needs normalising before it is a name list, and the normalisation is
not cosmetic:

    Abacavir + dolutegravir + lamivudine    combination product, three ingredients
    Paracetamol (acetaminophen)             parenthetical alternate name
    Heparin sodium                          salt form; clinical text often says "heparin"
    Medicines for COVID-19                  a section heading, not a medicine
    BCG vaccine                             biological, not a small molecule

Getting this wrong quietly corrupts ground truth in a harness whose entire subject is
which surface forms a detector recognises.
"""

from pathlib import Path
import re

_HERE = Path(__file__).parent
_EML = _HERE / "who_eml_24.txt"

# Entries that are not medication names.
_NOT_A_MEDICINE = re.compile(
    r"^(medicines for |.*\bvaccine\b|.*\bimmunoglobulin\b|.*\bantivenom\b|.*\bantitoxin\b)",
    re.IGNORECASE,
)

# Salt, ester and hydrate qualifiers. Clinical text usually drops them, so the stem is
# what a detector will actually meet on the page.
#
# ONE source of truth. The detector needs the same list to extend a stem match over a
# trailing qualifier, and a duplicated copy silently drifted: calcium, hydrobromide and
# salt were missing from it, so three salt forms scored as partial redactions.
QUALIFIER_WORDS = (
    "sodium", "potassium", "calcium", "magnesium", "hydrochloride", "hydrobromide",
    "sulfate", "sulphate", "phosphate", "acetate", "succinate", "tartrate", "maleate",
    "mesilate", "mesylate", "citrate", "carbonate", "gluconate", "lactate", "nitrate",
    "stearate", "palmitate", "valerate", "dipropionate", "disoproxil", "fumarate",
    "besilate", "base", "salt",
)
_QUALIFIER = re.compile(r"\s+(" + "|".join(QUALIFIER_WORDS) + r")\b.*$", re.IGNORECASE)


# Class terms, devices and formulation descriptors. These appear in the published list as
# entries or sub-entries but are not names a clinician writes on a medication line, which
# is the only population this harness cares about.
_NOT_A_NAME = re.compile(
    r"\b(agents?|antibodies|antibody|device|complex|recombinant|plasma-derived|liposomal"
    r"|long-acting|rapid-acting|intermediate-acting|short-acting|analogue|hand rub"
    r"|concentrate|solution|injection|tablet|powder|inhaler|patch|pessary|suppository)\b",
    re.IGNORECASE,
)


def normalise(entry: str) -> list[str]:
    """One published entry to zero or more canonical names.

    Multi-word names are kept. An earlier version required a single token, which quietly
    discarded 106 entries including acetylsalicylic acid, clavulanic acid, amphotericin b
    and the epoetins. In a harness about which surface forms get recognised, silently
    dropping real names from the reference set is the worst available bug, because it
    shows up as a detector doing well rather than as an error.
    """
    entry = entry.strip()
    if not entry or _NOT_A_MEDICINE.match(entry):
        return []
    # "Paracetamol (acetaminophen)" yields both; the alternate is a real surface form.
    alternates = re.findall(r"\(([^)]+)\)", entry)
    entry = re.sub(r"\([^)]*\)", " ", entry)
    # Combinations are written with either separator in the published list.
    parts = re.split(r"\s*\+\s*|\s+-\s+", entry)
    names = [p.strip() for p in parts] + [a.strip() for a in alternates]

    out = []
    for n in names:
        if _NOT_A_NAME.search(n):
            continue
        n = _QUALIFIER.sub("", n).strip().lower()
        n = re.sub(r"[^a-z\- ]", "", n).strip()
        # Stripping "gluconate" from "calcium gluconate" leaves an element, which then
        # matches every mineral supplement on the page. Not a medicine name.
        if n in {"calcium", "sodium", "potassium", "magnesium", "zinc", "iron"}:
            continue
        if len(n) > 3 and len(n.split()) <= 3:
            out.append(n)
    return out


SEED = """
abacavir aciclovir albendazole allopurinol amikacin amiodarone amitriptyline amlodipine
amoxicillin ampicillin artesunate atenolol azathioprine azithromycin benzylpenicillin
carbamazepine ceftriaxone chloramphenicol ciclosporin ciprofloxacin cisplatin clindamycin
dexamethasone diazepam digoxin doxycycline enalapril erythromycin ethambutol fluconazole
fluoxetine furosemide gentamicin gliclazide haloperidol hydrochlorothiazide ibuprofen
isoniazid ivermectin ketamine lamivudine levothyroxine lidocaine mebendazole meropenem
mercaptopurine metformin methotrexate metronidazole midazolam morphine nevirapine
nifedipine nitrofurantoin omeprazole ondansetron paracetamol phenytoin prednisolone
propranolol pyrazinamide quinine rifampicin salbutamol senna simvastatin spironolactone
sulfadiazine sulfamethoxazole sulfasalazine tamoxifen trimethoprim vancomycin warfarin
zidovudine
"""


def salt_forms(path: Path | None = None) -> dict[str, str]:
    """Canonical name -> the published form carrying its salt or ester qualifier.

    `normalise` strips these so the reference set holds stems, which is what clinical text
    usually writes. But the published forms are real surface forms too, and taking them
    from the source beats inventing them: "Morphine sulfate" is what the WHO list says.
    """
    source = path or (_EML if _EML.exists() else None)
    if source is None:
        return {}
    out: dict[str, str] = {}
    for line in source.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or _NOT_A_MEDICINE.match(line):
            continue
        if _QUALIFIER.search(line) and "+" not in line:
            stem = _QUALIFIER.sub("", line).strip().lower()
            stem = re.sub(r"[^a-z\- ]", "", stem).strip()
            full = re.sub(r"[^A-Za-z\- ]", "", line).strip().lower()
            # Keep only clean stem/full pairs: one extra qualifier word, and the stem
            # must survive normalisation as a real name. Drops orphans like "calcium"
            # (excluded as an element) and artefacts like "chlorine base compound".
            if (stem and stem not in out and len(stem) > 3
                    and full.startswith(stem)
                    and len(full.split()) == len(stem.split()) + 1):
                out[stem] = full
    real = set(load(path))
    return {k: v for k, v in out.items() if k in real}


def load(path: Path | None = None) -> list[str]:
    """Canonical medication names, normalised and deduplicated."""
    source = path or (_EML if _EML.exists() else None)
    if source is None:
        return sorted(set(SEED.split()))
    names: set[str] = set()
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        names.update(normalise(line))
    return sorted(names)
