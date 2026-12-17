"""IBAN redaction tests. Synthetic PDFs only — no real bank data."""

from __future__ import annotations

import re

import pytest

from bewerbungsmappe.redact import _is_iban, mask_iban, redact_ibans

pymupdf = pytest.importorskip("pymupdf")

IBAN_RE = re.compile(r"[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{2,4}){2,8}")


def _pdf_with_text(path, text: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((40, 60), text, fontsize=10)
    doc.save(str(path))
    doc.close()


def _extract(path) -> str:
    doc = pymupdf.open(str(path))
    t = "".join(p.get_text() for p in doc)
    doc.close()
    return t


def test_is_iban_accepts_valid_and_rejects_noise():
    assert _is_iban("DE89 3704 0044 0532 0130 00")  # 22, German
    assert _is_iban("DE02120300000000202051")
    assert not _is_iban("AG BERLIN")
    assert not _is_iban("DE89 3704")  # too short
    # a German IBAN with an extra trailing group is the wrong length
    assert not _is_iban("DE89 3704 0044 0532 0130 00 41752")


def test_mask_keeps_last_four():
    assert mask_iban("DE02 1203 0000 0000 2020 51") == "•••• 2051"


def test_redact_removes_iban_text_and_masks(tmp_path):
    src = tmp_path / "statement.pdf"
    _pdf_with_text(src, "IBAN DE89 3704 0044 0532 0130 00 Betrag 1.245,33")
    out = tmp_path / "redacted.pdf"
    n = redact_ibans(src, out)
    assert n == 1
    text = _extract(out)
    # the full IBAN must be gone from the content stream
    assert not [m for m in IBAN_RE.findall(text) if sum(c.isdigit() for c in m) >= 10]
    assert "0532" not in text  # a middle group is gone
    assert "3000" in text  # last four kept as the mask tail
    # the surrounding, non-IBAN text survives
    assert "Betrag" in text


def test_redact_leaves_iban_free_pdf_untouched(tmp_path):
    src = tmp_path / "plain.pdf"
    _pdf_with_text(src, "Gehaltsabrechnung Oktober 2026 Netto 3.219,00")
    out = tmp_path / "out.pdf"
    assert redact_ibans(src, out) == 0
    assert "Gehaltsabrechnung" in _extract(out)
