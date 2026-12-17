"""IBAN redaction for package source documents.

Rental applications expose bank details (payslips, rent-payment proofs) that the
landlord does not need in full. This module finds IBANs in a PDF and redacts
them, keeping only the last four characters so a payment can still be
cross-referenced without disclosing the full account number.

Redaction is TRUE removal: the underlying text is deleted from the content
stream (via PyMuPDF `apply_redactions`), not merely covered — a black box you
can copy text out of is not redaction. Originals are never modified; callers
pass an output path and the source is read-only.

PyMuPDF is an optional, build/runtime-local dependency. `redact_ibans` degrades
gracefully (returns False, writes nothing) if it is unavailable, so the caller
can decide whether a missing redactor should block assembly.
"""

from __future__ import annotations

import re
from itertools import groupby
from pathlib import Path

# A compact IBAN: country (2 letters) + 2 check digits + national part. Lengths
# are country-specific and fixed (DE=22, AT=20, NL=18, …), 15–34 overall. We
# detect by scanning contiguous word-runs and taking the SHORTEST valid match so
# a trailing account/amount token on the same line
# ("DE89 3704 0044 0532 0130 00 41752 1.245,33") is not absorbed.
_IBAN_CORE = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$")
_MIN_DIGITS = 10
_KEEP_TAIL = 4  # trailing chars left visible

# Known IBAN lengths by country code, used to pin the exact match length and
# avoid swallowing adjacent digits. Extend as needed.
_IBAN_LEN = {"DE": 22, "AT": 20, "NL": 18, "CH": 21, "FR": 27, "GB": 22, "ES": 24, "IT": 27}


def _is_iban(s: str) -> bool:
    compact = s.replace(" ", "")
    if not _IBAN_CORE.match(compact):
        return False
    if sum(c.isdigit() for c in compact) < _MIN_DIGITS:
        return False
    expected = _IBAN_LEN.get(compact[:2])
    return expected is None or len(compact) == expected


def mask_iban(s: str) -> str:
    """'DE02 1203 … 2051' -> '•••• 2051' (keep the last 4 characters)."""
    compact = s.replace(" ", "")
    return "•••• " + compact[-_KEEP_TAIL:]


def find_iban_spans(page) -> list[tuple[object, str]]:
    """Return (Rect, iban_text) for every IBAN on a PyMuPDF page.

    Words are grouped per text line, then contiguous word runs whose joined text
    equals an IBAN match are mapped back to a bounding rectangle. This is robust
    to how a PDF chunks the number across spans.
    """
    import pymupdf

    words = page.get_text("words")  # (x0,y0,x1,y1, word, block, line, wordno)
    words.sort(key=lambda w: (w[5], w[6], w[7]))
    spans: list[tuple[object, str]] = []
    for _key, grp in groupby(words, key=lambda w: (w[5], w[6])):
        line = list(grp)
        i = 0
        while i < len(line):
            # Greedily extend a run from word i while it stays a prefix of a
            # plausible IBAN, and remember the longest run that IS a full IBAN.
            best_j = None
            compact = ""
            for j in range(i, len(line)):
                # A country-prefixed run of letters+digits only; stop early if a
                # word breaks the alnum shape (e.g. an amount "1.245,33").
                if not re.match(r"^[A-Z0-9]+$", line[j][4]):
                    break
                compact += line[j][4]
                if _is_iban(compact):
                    best_j = j + 1
                    break  # shortest valid IBAN wins; don't absorb trailing tokens
            if best_j is not None:
                run = line[i:best_j]
                s = " ".join(w[4] for w in run)
                rect = pymupdf.Rect(
                    min(w[0] for w in run),
                    min(w[1] for w in run),
                    max(w[2] for w in run),
                    max(w[3] for w in run),
                )
                spans.append((rect, s))
                i = best_j
            else:
                i += 1
    return spans


def redact_ibans(src: str | Path, out: str | Path) -> int:
    """Redact every IBAN in `src`, writing the result to `out`.

    Returns the number of IBANs redacted. Raises RuntimeError if PyMuPDF is not
    installed (the caller decides whether that is fatal). The source file is
    opened read-only and never modified.
    """
    try:
        import pymupdf
    except ImportError as e:  # pragma: no cover - environment dependent
        raise RuntimeError("PyMuPDF (pymupdf) is required for IBAN redaction") from e

    doc = pymupdf.open(str(src))
    count = 0
    for page in doc:
        spans = find_iban_spans(page)
        for rect, _iban in spans:
            # Redact with a white fill: this deletes the underlying text from the
            # content stream (true removal) and leaves a clean area to print the
            # masked replacement into. apply_redactions() clears everything under
            # the rect, so the mask text must be drawn afterwards.
            page.add_redact_annot(rect, fill=(1, 1, 1))
            count += 1
        if spans:
            page.apply_redactions()
            for rect, iban in spans:
                # Draw the masked tail (e.g. "•••• 2051") where the IBAN was.
                # insert_text places glyphs at a baseline point (not constrained
                # by a box height, which is often < the font size for a one-line
                # field). Sit the baseline just above the rect bottom.
                fontsize = max(6.0, min(8.0, rect.height))
                page.insert_text(
                    pymupdf.Point(rect.x0, rect.y1 - 1.5),
                    mask_iban(iban),
                    fontsize=fontsize,
                    color=(0.2, 0.2, 0.2),
                )
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out), garbage=4, deflate=True)
    doc.close()
    return count
