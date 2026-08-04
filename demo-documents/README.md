# Demonstration documents

A small curated set, built by `build.py`, for showing the harness to someone in the
time they will actually give you. The main corpus is generated and stratified for
measurement; these four are fixed, short, and each makes exactly one point.

```bash
python3 demo-documents/build.py             # render the documents
python3 demo-documents/build.py --vendor    # also run the commercial arm
```

| Document | What it shows |
|---|---|
| `01_the_gap.pdf` | Identifiers removed correctly, every medicine left behind. The thesis. |
| `02_label_eaten.pdf` | A label/value layout, where a line-granular box takes the field label with the value. |
| `03_decoy.pdf` | Two phone-shaped strings that are not personal data, and what removing them costs the record. |
| `04_prose.pdf` | The same categories in running prose. Layout is the only variable. |

Content is fixed rather than sampled, because a demonstration has to say the same thing
twice. Ground truth is still a by-product of construction: every document goes through the
same `Emitter` as the main corpus, so nothing is labelled after the fact.

**No real patient data.** Every name, date, address and number is invented, and the
medication names come from the WHO Essential Medicines List (see the licence note in the
project README).

`index.json` carries the measured per-arm result for each document, so the set can be
regenerated and re-checked rather than trusted.
