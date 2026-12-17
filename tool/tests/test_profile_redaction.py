"""Profile redaction: config-driven, verified, originals untouched. Synthetic data only."""

from pathlib import Path

import pymupdf
import pytest

from bewerbungsmappe.profile_redaction import (
    RedactionConfig,
    RedactionConfigError,
    leaks,
    redact_tree,
    verify_tree,
)

FAKE_IBAN = "DE89 3704 0044 0532 0130 00"   # the standard documentation IBAN
FAKE_STEUER = "12345678901"
FAKE_SVNR = "12010190M123"


def _text_pdf(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    d = pymupdf.open()
    p = d.new_page()
    for i, t in enumerate(lines):
        p.insert_text((72, 100 + 20 * i), t, fontsize=10)
    d.save(str(path))


@pytest.fixture
def originals(tmp_path):
    src = tmp_path / "_originals"
    _text_pdf(src / "payslips" / "erika" / "Payslip_2026-09.pdf",
              [f"IBAN: {FAKE_IBAN}", f"Steuer-ID: {FAKE_STEUER}", f"SV-Nr: {FAKE_SVNR}", "Netto 2.000"])
    _text_pdf(src / "passports" / "Passport_Erika.pdf", ["ID 0123456789 CAN 123456"])
    _text_pdf(src / "schufa" / "SCHUFA_Erika.pdf", ["Score ok"])
    (src / "redaction.yaml").write_text(
        "scans:\n  passports/Passport_Erika.pdf:\n    - {page: 0, rect: [60, 85, 300, 110]}\n"
        "text_redact:\n  - 'payslips/**/*.pdf'\n"
    )
    return src


def test_redacts_and_verifies_clean(originals, tmp_path):
    out = tmp_path / "profile"
    cfg = RedactionConfig.load(originals / "redaction.yaml")
    before = (originals / "payslips/erika/Payslip_2026-09.pdf").read_bytes()
    log = redact_tree(originals, out, cfg)
    assert any(line.startswith("scan  passports/") for line in log)
    assert any("iban=1" in line and "steuerid=1" in line and "svnr=1" in line for line in log)
    # originals untouched
    assert (originals / "payslips/erika/Payslip_2026-09.pdf").read_bytes() == before
    text = pymupdf.open(str(out / "payslips/erika/Payslip_2026-09.pdf"))[0].get_text()
    assert FAKE_STEUER not in text and FAKE_SVNR not in text
    assert FAKE_IBAN.replace(" ", "") not in text.replace(" ", "")
    assert "3000" in text  # masked tail kept
    scan = pymupdf.open(str(out / "passports/Passport_Erika.pdf"))[0]
    assert scan.get_text().strip() == "" and len(scan.get_images()) == 1
    assert leaks(verify_tree(out, cfg)) == []


def test_verify_flags_unredacted_copy(originals, tmp_path):
    out = tmp_path / "profile"
    cfg = RedactionConfig.load(originals / "redaction.yaml")
    cfg.text_redact = []  # forget to redact payslips
    redact_tree(originals, out, cfg)
    findings = verify_tree(out, cfg)
    assert any("IBAN" in f for f in findings)
    assert any("Steuer-ID" in f for f in findings)
    # findings never echo the value
    assert not any(FAKE_STEUER in f or "0532" in f for f in findings)


def test_missing_config_is_an_error(tmp_path):
    with pytest.raises(RedactionConfigError):
        RedactionConfig.load(tmp_path / "nope.yaml")


def test_refuses_same_folder(originals):
    cfg = RedactionConfig.load(originals / "redaction.yaml")
    with pytest.raises(RedactionConfigError):
        redact_tree(originals, originals, cfg)


def test_example_config_loads():
    repo = Path(__file__).resolve().parents[1]
    cfg = RedactionConfig.load(repo / "examples" / "redaction.example.yaml")
    assert cfg.action_for("payslips/x/Payslip_2026-01.pdf") == "text"
    assert cfg.action_for("passports/Passport_Max.pdf") == "scan"
    assert cfg.action_for("schufa/SCHUFA_Max.pdf") == "copy"
