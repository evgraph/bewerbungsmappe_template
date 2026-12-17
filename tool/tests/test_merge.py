from pathlib import Path

import pytest
from pypdf import PdfReader

from bewerbungsmappe.merge import AssemblySection, OutputExistsError, assemble
from tests.conftest import _blank_pdf


def _sections(tmp_path: Path):
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    _blank_pdf(a, pages=2)
    _blank_pdf(b, pages=3)
    return [
        AssemblySection("begleitschreiben", [a]),
        AssemblySection("schufa", [b]),
    ]


def test_assemble_order_and_pages(tmp_path):
    out = tmp_path / "out" / "Bewerbungsmappe.pdf"
    report = assemble(_sections(tmp_path), out)
    assert out.is_file()
    assert report.total_pages == 5
    assert report.section_pages == {"begleitschreiben": 2, "schufa": 3}
    assert report.reopened_ok
    assert len(PdfReader(str(out)).pages) == 5


def test_refuses_overwrite(tmp_path):
    out = tmp_path / "Bewerbungsmappe.pdf"
    assemble(_sections(tmp_path), out)
    with pytest.raises(OutputExistsError):
        assemble(_sections(tmp_path), out)
    # explicit overwrite works
    report = assemble(_sections(tmp_path), out, overwrite=True)
    assert report.reopened_ok


def test_sources_not_modified(tmp_path):
    secs = _sections(tmp_path)
    before = {s.paths[0]: s.paths[0].read_bytes() for s in secs}
    assemble(secs, tmp_path / "out.pdf")
    for path, data in before.items():
        assert path.read_bytes() == data


def test_assembly_preserves_filled_form(tmp_path, landlord_form):
    """A filled AcroForm (e.g. the Selbstauskunft) must keep its field values
    and checkbox states when merged into the package. Regression: add_page()
    dropped the /AcroForm, blanking every text field in the output."""
    from bewerbungsmappe.selbstauskunft import Mapping, fill_selbstauskunft
    from bewerbungsmappe.profile import Declarations, Profile, Tenant

    template, mapping = landlord_form

    base = dict(anschrift="Teststr. 1", nettoeinkommen_eur=4200, arbeitgeber="ACME")
    prof = Profile(
        tenants={
            "t1": Tenant(
                name_vorname="Muster Erika",
                declarations=Declarations(mietrueckstaende=False),
                **base,
            ),
            "t2": Tenant(name_vorname="Muster Max", **base),
        }
    )
    m = Mapping.load(mapping)
    filled = tmp_path / "selbstauskunft.pdf"
    fill_selbstauskunft(template, m, {"profile": prof, "apartment": {}}, filled)

    letter = tmp_path / "letter.pdf"
    _blank_pdf(letter, pages=1)
    out = tmp_path / "pkg.pdf"
    assemble(
        [
            AssemblySection("begleitschreiben", [letter]),
            AssemblySection("selbstauskunft", [filled]),
        ],
        out,
    )

    r = PdfReader(str(out))
    assert "/AcroForm" in r.trailer["/Root"], "merged package lost its AcroForm"
    fields = r.get_fields()
    assert fields["t1_name"]["/V"] == "Muster Erika"
    assert fields["t1_netto"]["/V"] == "4.200 €"
    assert fields["t1_decl_mietrueckstaende_nein"]["/V"] == "/Yes"


def test_image_converted_to_pdf(tmp_path):
    from PIL import Image

    img = tmp_path / "id.jpg"
    Image.new("RGB", (400, 250), (200, 200, 200)).save(img)
    out = tmp_path / "out.pdf"
    report = assemble([AssemblySection("id_copies", [img])], out)
    assert report.total_pages == 1
    assert len(PdfReader(str(out)).pages) == 1
