"""Detector backends behind one interface.

A detector takes text and returns spans. It knows nothing about difficulty tiers, about
the corpus that produced the text, or about what other detectors are in the pipeline.
That last constraint is what lets the deny-list layer travel between a text-mode harness
and a document-mode pipeline unchanged.
"""

from __future__ import annotations

import re
from typing import Protocol, Sequence

from ..corpus import Span
from ..variants import Variant, HELD_OUT_FROM, enforce_hold_out
from ..data.eml_seed import QUALIFIER_WORDS


class Detector(Protocol):
    name: str

    def detect(self, text: str) -> list[Span]:
        ...


class Composite:
    """Several detectors over the same text. This is how a gap layer is bolted on."""

    def __init__(self, name: str, parts: Sequence[Detector]) -> None:
        self.name = name
        self.parts = list(parts)

    def detect(self, text: str) -> list[Span]:
        return [s for p in self.parts for s in p.detect(text)]


class RegexPII:
    """Naive identifier matching: the thing everyone writes before reaching for a tool.

    It has no way to tell a phone number from a phone-shaped policy reference, which is
    the over-redaction failure mode made concrete.
    """

    name = "regex"
    PHONE = re.compile(r"\b08\d\s\d{3}\s\d{4}\b")
    DOB = re.compile(r"\b\d{2}/\d{2}/(19|20)\d{2}\b")

    def detect(self, text: str) -> list[Span]:
        out = [Span(m.start(), m.end(), "PHONE") for m in self.PHONE.finditer(text)]
        out += [Span(m.start(), m.end(), "DOB") for m in self.DOB.finditer(text)]
        return out


class DrugDenyList:
    """The gap layer.

    A word list of medication names, which is exactly what you would add to any PII
    detector as a custom recogniser. Built from tiers below HELD_OUT_FROM only, so it is
    never told about the orthographic divergences, typos or abbreviations it is being
    scored on.

    This class knows nothing about any other detector. That is deliberate: it is the one
    piece that has to compose with both an open-source analyzer and a commercial engine.
    """

    name = "drugs"

    def __init__(self, variants: list[Variant]) -> None:
        # The hold-out has to be enforced across the WHOLE list, not per canonical name.
        # A tier-2 divergence of one drug can be a tier-0 canonical of another: the WHO
        # list publishes "Paracetamol (acetaminophen)", so acetaminophen is canonical AND
        # a held-out variant. Leaving it in the deny list scores a hit on a form the
        # detector was supposed to be blind to, and the contamination grows with list
        # size, which is how it presents as the detector getting better.
        held = {v.surface.lower() for v in variants if v.tier >= HELD_OUT_FROM}
        given = {v.surface.lower() for v in variants if v.tier < HELD_OUT_FROM}
        self.excluded = sorted(given & held)
        self.terms = sorted(given - held, key=len, reverse=True)
        enforce_hold_out(self.terms, variants)
        # Index the full phrase AND every distinctive token inside it. Clinical notes
        # write "glargine 20 units nocte" without the word insulin, and glargine, lispro,
        # aspart, detemir and degludec appear nowhere else in English. A phrase-only index
        # misses real usage; a token-only index cannot cover the whole span.
        standalone = set(self.terms)
        surfaces: set[str] = set(self.terms)
        for t in self.terms:
            words = t.split()
            if len(words) > 1:
                surfaces.update(
                    w for w in words
                    if len(w) >= 6 and w not in self._GENERIC and w not in standalone
                )
        # Longest first, so the phrase is tried before any token it contains.
        self.surfaces = sorted(surfaces, key=len, reverse=True)
        self._re = re.compile(
            r"\b(" + "|".join(self._pattern(t, standalone) for t in self.surfaces) + r")\b",
            re.IGNORECASE,
        )

    # Words that carry no identifying weight on their own. Anchoring on one of these
    # would fire on every mineral supplement and every dose line in the document.
    _GENERIC = {"acid", "oxide", "chloride", "sulfate", "sulphate", "water", "sodium",
                "calcium", "potassium", "magnesium", "iron", "zinc", "complex", "b"}

    @staticmethod
    def _pattern(term: str, standalone: set[str]) -> str:
        """Anchor on the distinctive token, still match the whole name.

        `acetylsalicylic` and `clavulanic` appear nowhere else in English, while `acid`
        is meaningless alone. Requiring the exact bigram fails on a line wrap or a hyphen;
        anchoring on the stem does not. The tail stays in the pattern so the returned span
        covers the full name, which the coverage rule requires: matching `acetylsalicylic`
        and leaving `acid` behind is harmless in substance but is a partial span, and the
        scorer is deliberately strict about those.

        The stem is only safe as an anchor when it is not itself a valid name. `insulin`
        is, and making its tail optional made every `insulin X` pattern match bare
        `insulin`, so the first alternative won and `insulin lispro` became unreachable.
        Optional tails and longest-match do not coexist.
        """
        words = term.split()
        head = words[0]
        anchorable = (
            len(words) > 1
            and head not in DrugDenyList._GENERIC
            and len(head) >= 6
            and head not in standalone
        )
        # A stem match must cover a trailing salt qualifier or the span is only partly
        # redacted. "morphine" inside "morphine sulfate" leaves `sulfate` on the page,
        # which leaks nothing but is not a redacted span, and the scorer is strict.
        salt = r"(?:[\s-]+(?:" + "|".join(QUALIFIER_WORDS) + r"))?"
        if anchorable:
            tail = r"".join(rf"(?:[\s-]+{re.escape(w)})?" for w in words[1:])
            return re.escape(head) + tail + salt
        return r"[\s-]+".join(re.escape(w) for w in words) + salt

    def detect(self, text: str) -> list[Span]:
        return [Span(m.start(), m.end(), "DRUG") for m in self._re.finditer(text)]


class Presidio:
    """Microsoft Presidio, run unmodified.

    Imports lazily and reports itself unavailable rather than failing the run, so the
    harness produces a complete result on a machine where it is not installed. Same
    pattern as a Testcontainers test that self-disables without Docker.

        pip install presidio-analyzer presidio-anonymizer
        python -m spacy download en_core_web_lg
    """

    name = "presidio"
    MAP = {
        "PERSON": "NAME",
        "PHONE_NUMBER": "PHONE",
        "DATE_TIME": "DOB",
        "EMAIL_ADDRESS": "EMAIL",
        "LOCATION": "LOCATION",
    }

    def __init__(self) -> None:
        self._engine = None
        try:
            from presidio_analyzer import AnalyzerEngine
            self._engine = AnalyzerEngine()
        except Exception as exc:              # noqa: BLE001 - availability, not correctness
            self.unavailable = str(exc).split("\n")[0]

    @property
    def available(self) -> bool:
        return self._engine is not None

    def detect(self, text: str) -> list[Span]:
        if self._engine is None:
            return []
        results = self._engine.analyze(text=text, language="en")
        return [
            Span(r.start, r.end, self.MAP.get(r.entity_type, r.entity_type))
            for r in results
        ]
