"""Client for a commercial document API that returns PII bounding boxes.

Deliberately depends on `requests` and nothing else. No PDF library, no project
internals beyond a rectangle type, so the same module runs in three places that will not
all have the same environment: a workstation, a box with network access, and whatever
hosts the demo.

**Credentials come from the environment only.** There is no argument to pass a secret in,
because an argument gets a default, a default gets committed, and that is the whole
failure. `.env` is gitignored and a pre-commit hook blocks the file and the shapes.

**Every response is cached on disk**, keyed by a hash of the file plus the method and
parameters. The endpoint is metered with no free tier, so re-running the harness must not
re-bill the account. The cache lives in `.cache/`, which is gitignored: responses echo
back document content, and this project's documents are synthetic but the habit should
not depend on that.

⚠️ **This is an adapter, not a scored arm.** The harness measures open-source reference
implementations, and running it against a commercial product would turn a general finding
into a defect report on someone's shipping software. This exists so a gap layer can be
composed *with* a commercial detector, which is the useful direction.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

Rect = tuple[float, float, float, float]

_ROOT = Path(__file__).resolve().parent.parent

# Overridable because the module has to run somewhere with a read-only filesystem.
# Cloud Run gives you /tmp and nothing else writable, and deriving the cache location
# from the source file would fail there in a way that only shows up on deploy.
_CACHE = Path(os.environ.get("NITRO_CACHE_DIR") or (_ROOT / ".cache"))


class Unavailable(RuntimeError):
    pass


def _load_env() -> dict[str, str]:
    """Process environment, with `.env` filling gaps. Never the other way round.

    A value already exported wins, so a deployment can inject secrets without a file
    existing at all, which is how this has to behave once it is not on a workstation.
    """
    env = dict(os.environ)
    f = _ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.strip())
    return env


@dataclass(frozen=True)
class PIIBox:
    """One detection, already converted to this project's rectangle convention.

    The vendor returns `[x, y, w, h]`. Everything here speaks `(x0, y0, x1, y1)`, the
    same as the truth boxes, and the conversion happens once, at the boundary. Two
    rectangle conventions circulating in one codebase is a bug generator, and a box in
    the wrong place still looks like a plausible answer.
    """
    page: int
    rect: Rect
    kind: str
    text: str
    confidence: float

    @staticmethod
    def from_api(d: dict) -> "PIIBox":
        x, y, w, h = d["boundingBox"]
        return PIIBox(
            page=int(d.get("pageIndex", 0)),
            rect=(float(x), float(y), float(x) + float(w), float(y) + float(h)),
            kind=str(d.get("PIIType", "")),
            text=str(d.get("textPiece") or d.get("text") or ""),
            confidence=float(d.get("confidence", 0.0)),
        )


class Nitro:
    """Token handling, caching, and the two calls the pipeline needs."""

    name = "nitro"

    def __init__(self) -> None:
        env = _load_env()
        self.base = env.get("NITRO_API_BASE", "https://api.gonitro.dev").rstrip("/")
        self.token_url = env.get("NITRO_TOKEN_URL", f"{self.base}/oauth/token")
        self._id = env.get("NITRO_CLIENT_ID", "")
        self._secret = env.get("NITRO_CLIENT_SECRET", "")
        self._token = ""
        self._expires = 0.0
        self.unavailable = ""
        if not (self._id and self._secret):
            self.unavailable = "NITRO_CLIENT_ID / NITRO_CLIENT_SECRET not set"
        else:
            try:
                import requests           # noqa: F401
            except Exception as exc:      # noqa: BLE001
                self.unavailable = f"requests not importable ({exc})"

    @property
    def available(self) -> bool:
        return not self.unavailable

    # -- auth ------------------------------------------------------------------

    def _bearer(self) -> str:
        """Access token, refreshed a minute before it expires.

        The token endpoint rejects credentials in the body and requires HTTP Basic,
        which the error message says plainly. Recorded here because it is the kind of
        thing that otherwise gets rediscovered.
        """
        if not self.available:
            raise Unavailable(self.unavailable)
        if self._token and time.time() < self._expires - 60:
            return self._token

        import requests
        r = requests.post(
            self.token_url,
            auth=(self._id, self._secret),
            data={"grant_type": "client_credentials"},
            timeout=30,
        )
        r.raise_for_status()
        d = r.json()
        self._token = d["access_token"]
        self._expires = time.time() + float(d.get("expires_in", 3600))
        return self._token

    # -- cache -----------------------------------------------------------------

    @staticmethod
    def _key(blob: bytes, method: str, params: dict) -> str:
        h = hashlib.sha256()
        h.update(blob)
        h.update(method.encode())
        h.update(json.dumps(params, sort_keys=True).encode())
        return h.hexdigest()[:32]

    def _cached(self, key: str, suffix: str) -> Path:
        _CACHE.mkdir(exist_ok=True)
        return _CACHE / f"{key}.{suffix}"

    # -- calls -----------------------------------------------------------------

    def _post(self, group: str, blob: bytes, method: str, params: dict,
              binary: bool) -> bytes:
        """One multipart call. `params` travels as a JSON string form field."""
        import requests
        r = requests.post(
            f"{self.base}/{group}",
            headers={
                "Authorization": f"Bearer {self._bearer()}",
                "Accept": "application/octet-stream" if binary else "application/json",
            },
            files={"file": ("document.pdf", blob, "application/pdf")},
            data={"method": method, "params": json.dumps(params)},
            timeout=180,
        )
        if r.status_code >= 400:
            # Surface the server's own message: this API explains itself well, and
            # swallowing that turns a five-second fix into an afternoon.
            raise RuntimeError(f"{group}/{method} -> HTTP {r.status_code}: {r.text[:400]}")
        return r.content

    @staticmethod
    def tighten(boxes: list[PIIBox]) -> list[PIIBox]:
        """Keep the tightest box per detected string, per page.

        The endpoint runs more than one detection pass and returns all of them, so the
        same value arrives twice: once bounded to the text line, which begins at the
        left margin, and once bounded to the glyphs. Both are legitimate answers to
        "where is this", but only one is the right input to a redaction.

        The line-granular box starts at the margin, so on a label/value layout it also
        covers the label. Redacting `DOB:` along with the date removes structure that
        was never sensitive, which this project counts as a first-class failure rather
        than an acceptable margin. Area is the discriminator.

        Note the two passes can disagree on the type as well as the box: a
        phone-shaped policy reference came back as PHONE at 0.98 from one and as a
        health-service number at 0.56 from the other. Keeping the tighter box also
        happens to keep the more specific claim, which is worth knowing but is not why
        the rule exists.
        """
        best: dict[tuple[int, str], PIIBox] = {}
        for b in boxes:
            key = (b.page, b.text)
            area = (b.rect[2] - b.rect[0]) * (b.rect[3] - b.rect[1])
            cur = best.get(key)
            if cur is None:
                best[key] = b
                continue
            cur_area = (cur.rect[2] - cur.rect[0]) * (cur.rect[3] - cur.rect[1])
            if area < cur_area:
                best[key] = b
        return list(best.values())

    def extract_pii(self, pdf: bytes, language: str = "en") -> list[PIIBox]:
        method, params = "extract-pii-bounding-boxes", {"language": language}
        cache = self._cached(self._key(pdf, method, params), "json")
        if cache.exists():
            payload = json.loads(cache.read_text())
        else:
            payload = json.loads(self._post("extractions", pdf, method, params, False))
            cache.write_text(json.dumps(payload))
        result = payload.get("result", payload)
        return [PIIBox.from_api(b) for b in result.get("PIIBoxes", [])]

    def ocr(self, pdf: bytes, language: str = "english") -> bytes:
        # Note the language vocabulary differs between endpoints: PII extraction takes
        # ISO-ish codes ("en"), OCR takes full names ("english"). Not a guess; the API
        # enumerates the valid set in its 422.
        """Put a text layer back on a scanned page.

        The rasterised corpus has no extractable text at all, which makes it unscoreable
        rather than merely harder: with nothing to extract, every span would appear to
        have been removed and the arm would report a flawless 100%. OCR is what turns the
        scanned case into a measurement instead of a fabrication.
        """
        method, params = "ocr", {"language": language}
        cache = self._cached(self._key(pdf, method, params), "pdf")
        if cache.exists():
            return cache.read_bytes()
        out = self._post("transformations", pdf, method, params, True)
        cache.write_bytes(out)
        return out

    def redact(self, pdf: bytes, boxes: list[tuple[int, Rect]]) -> bytes:
        """Remove the given rectangles. Returns the finished PDF.

        Converts back to the vendor's `[x, y, w, h]` at the boundary, mirroring
        `PIIBox.from_api`, so the round trip is symmetrical and testable.
        """
        redactions = [
            {"pageIndex": page,
             "boundingBox": [r[0], r[1], r[2] - r[0], r[3] - r[1]]}
            for page, r in boxes
        ]
        method, params = "redact", {"redactions": redactions}
        cache = self._cached(self._key(pdf, method, params), "pdf")
        if cache.exists():
            return cache.read_bytes()
        out = self._post("transformations", pdf, method, params, True)
        cache.write_bytes(out)
        return out
