"""Package check: catches leaks and slips, never echoes values. Synthetic data."""

import pymupdf

from bewerbungsmappe.package_check import check_package, contact_sheet


def _pdf(path, pages):
    d = pymupdf.open()
    for lines in pages:
        p = d.new_page()
        for i, t in enumerate(lines):
            p.insert_text((72, 100 + 20 * i), t, fontsize=10)
    d.save(str(path))
    return path


def test_clean_package(tmp_path):
    rep = check_package(_pdf(tmp_path / "ok.pdf", [["Selbstauskunft"], ["SCHUFA"], []]))
    assert rep.ok and rep.pages == 3
    assert any("image-only" in n for n in rep.notes)          # the blank 3rd page


def test_leaks_are_errors_without_values(tmp_path):
    pdf = _pdf(tmp_path / "bad.pdf", [["IBAN DE89 3704 0044 0532 0130 00"],
                                      ["Steuer-ID 12345678901"], ["SV 12010190M123"]])
    rep = check_package(pdf)
    assert not rep.ok
    assert [e.split(":")[0] for e in rep.errors] == ["p1", "p2", "p3"]
    assert not any("0532" in e or "12345678901" in e for e in rep.errors)


def test_footer_iban_and_mobile_numbers_are_not_errors(tmp_path):
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 100), "Mobil 01761234567", fontsize=10)          # 11 digits, leading 0
    p.insert_text((72, 800), "Bank IBAN DE89 3704 0044 0532 0130 00", fontsize=7)  # footer
    d.save(str(tmp_path / "f.pdf"))
    rep = check_package(tmp_path / "f.pdf")
    assert rep.ok
    assert any("footer" in w for w in rep.warnings)


def test_duplicate_page_and_expected_count(tmp_path):
    pdf = _pdf(tmp_path / "dup.pdf", [["Payslip 2026-09"], ["Payslip 2026-09"]])
    rep = check_package(pdf, expected_pages=3)
    assert any("identical to p1" in w for w in rep.warnings)
    assert any("expected 3" in w for w in rep.warnings)


def test_id_number_from_profile(tmp_path):
    class T:
        ausweisnummer = "L01X00T47"

    class P:
        def __init__(self):
            self.tenants = {"t1": T()}

    rep = check_package(_pdf(tmp_path / "id.pdf", [["Ausweis L01X00T47"]]), P())
    assert any("t1 ID-document number" in w for w in rep.warnings)
    assert not any("L01X00T47" in w for w in rep.warnings)


def test_contact_sheet(tmp_path):
    pdf = _pdf(tmp_path / "many.pdf", [[f"page {i}"] for i in range(14)])
    sheets = contact_sheet(pdf, tmp_path / "png")
    assert len(sheets) == 2 and all(p.is_file() for p in sheets)
