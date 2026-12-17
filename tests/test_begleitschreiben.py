from pathlib import Path

from pypdf import PdfReader

from bewerbungsmappe.begleitschreiben import build_content, render
from bewerbungsmappe.config import load_apartment
from bewerbungsmappe.profile import load_profile

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_content_uses_only_given_facts(synthetic_root, apartment_yaml):
    prof = load_profile(synthetic_root / "profile" / "profile.yaml")
    apt = load_apartment(apartment_yaml)
    content = build_content(prof, apt)
    joined = " ".join(content.paragraphs)
    assert "Muster Erika" in content.sender_line
    assert apt.reason_fit.strip() in joined


def test_optional_paragraph_omitted_without_data(synthetic_root, apartment_yaml):
    prof = load_profile(synthetic_root / "profile" / "profile.yaml")
    apt = load_apartment(apartment_yaml)
    apt.reason_fit = None
    apt.highlights = []
    content = build_content(prof, apt)
    assert any("fit paragraph" in o for o in content.omitted)


def test_render_produces_readable_pdf(synthetic_root, apartment_yaml, tmp_path):
    prof = load_profile(synthetic_root / "profile" / "profile.yaml")
    apt = load_apartment(apartment_yaml)
    out = tmp_path / "letter.pdf"
    render(prof, apt, out, TEMPLATES)
    assert out.is_file()
    reader = PdfReader(str(out))
    assert len(reader.pages) >= 1
