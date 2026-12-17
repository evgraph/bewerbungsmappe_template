"""Synthetic fixtures — NO real personal data anywhere in the test suite.

Builds a complete fake data root on a tmp path: synthetic profile, a synthetic
fillable Selbstauskunft PDF (a real AcroForm, generated here), and placeholder
source PDFs for every category.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)


def _mapping_field_names() -> list[str]:
    """All field names from the reviewed mapping — the synthetic template
    mirrors the real one so drift detection and filling are tested realistically."""
    mapping_file = (
        Path(__file__).resolve().parents[1]
        / "templates"
        / "selbstauskunft"
        / "immoscout24_v1.mapping.yaml"
    )
    data = yaml.safe_load(mapping_file.read_text())
    return [f["name"] for f in data["fields"]]


SYNTHETIC_FIELDS = _mapping_field_names()


def _blank_pdf(path: Path, pages: int = 1, text: str = "") -> None:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=595, height=842)
    with path.open("wb") as fh:
        w.write(fh)


def _make_acroform_pdf(path: Path, field_names: list[str]) -> None:
    """Create a real 3-page PDF with text-field widgets (an AcroForm)."""
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=595, height=842)

    # A default resource dict with a standard font, as /DA references /Helv.
    helv = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    dr = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/Helv"): writer._add_object(helv)})}
    )

    fields = []
    y = 760
    for i, name in enumerate(field_names):
        page = writer.pages[i % 3]
        annot = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/FT"): NameObject("/Tx"),
                NameObject("/T"): TextStringObject(name),
                NameObject("/V"): TextStringObject(""),
                NameObject("/DA"): TextStringObject("/Helv 0 Tf 0 g"),
                NameObject("/Rect"): ArrayObject(
                    [NumberObject(60), NumberObject(y), NumberObject(520), NumberObject(y + 18)]
                ),
                NameObject("/F"): NumberObject(4),
            }
        )
        ref = writer._add_object(annot)
        fields.append(ref)
        if "/Annots" in page:
            page[NameObject("/Annots")].append(ref)
        else:
            page[NameObject("/Annots")] = ArrayObject([ref])
        y -= 40
        if y < 80:
            y = 760

    acro = DictionaryObject(
        {
            NameObject("/Fields"): ArrayObject(fields),
            NameObject("/NeedAppearances"): BooleanObject(True),
            NameObject("/DA"): TextStringObject("/Helv 0 Tf 0 g"),
            NameObject("/DR"): dr,
        }
    )
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(acro)
    with path.open("wb") as fh:
        writer.write(fh)


@pytest.fixture
def synthetic_root(tmp_path: Path) -> Path:
    root = tmp_path / "nas"
    (root / "profile" / "passports").mkdir(parents=True)
    (root / "profile" / "schufa").mkdir(parents=True)
    (root / "profile" / "mietschuldenfreiheit").mkdir(parents=True)
    (root / "profile" / "payslips" / "erika").mkdir(parents=True)
    (root / "profile" / "payslips" / "max").mkdir(parents=True)
    (root / "templates").mkdir(parents=True)

    # Profile
    profile = {
        "tenants": {
            "t1": {
                "name_vorname": "Muster Erika",
                "geburtsdatum": "1990-01-01",
                "anschrift": "Musterstr. 1, 10115 Berlin",
                "arbeitgeber": "Beispiel GmbH",
                "nettoeinkommen_eur": 4200,
                "payslip_dir": "erika",
            },
            "t2": {
                "name_vorname": "Muster Max",
                "geburtsdatum": "1988-05-20",
                "anschrift": "Musterstr. 1, 10115 Berlin",
                "arbeitgeber": "Muster AG",
                "nettoeinkommen_eur": 3100,
                "payslip_dir": "max",
            },
        },
        "household": {"einziehende_personen": 2, "haustiere": ""},
        "obligations": {"teilzahlungen_eur": 0, "darlehen_eur": 0, "sonstige_eur": 0},
    }
    (root / "profile" / "profile.yaml").write_text(yaml.safe_dump(profile))

    # Synthetic fillable Selbstauskunft (flat templates/selbstauskunft.pdf)
    _make_acroform_pdf(root / "templates" / "selbstauskunft.pdf", SYNTHETIC_FIELDS)

    # Source documents
    _blank_pdf(root / "profile" / "schufa" / "SCHUFA_Erika.pdf", pages=2)
    _blank_pdf(root / "profile" / "schufa" / "SCHUFA_Max.pdf", pages=2)
    _blank_pdf(
        root / "profile" / "mietschuldenfreiheit" / "mietschuldenfreiheit.pdf", pages=1
    )
    _blank_pdf(root / "profile" / "passports" / "Erika_ID.pdf", pages=1)
    _blank_pdf(root / "profile" / "passports" / "Max_ID.pdf", pages=1)

    for d in ("2026-06-24", "2026-07-23", "2026-08-24"):
        _blank_pdf(root / "profile" / "payslips" / "erika" / f"Payslip_{d}.pdf")
        _blank_pdf(root / "profile" / "payslips" / "max" / f"Payslip_{d}.pdf")

    return root


@pytest.fixture
def apartment_yaml(tmp_path: Path) -> Path:
    apt = {
        "application_id": "test-app",
        "object_address_line1": "Musterallee 10",
        "landlord_name": "Hausverwaltung Beispiel GmbH",
        "nettokaltmiete_eur": 1450,
        "kaution_eur": 4350,
        "ort": "Berlin",
        "reason_fit": "Die Wohnung passt ideal zu uns.",
        "documents": {
            "account_statements": False,
            "employment_contract": False,
        },
    }
    p = tmp_path / "apartment.yaml"
    p.write_text(yaml.safe_dump(apt))
    return p


@pytest.fixture
def mapping_path() -> Path:
    return (
        Path(__file__).resolve().parents[1]
        / "templates"
        / "selbstauskunft"
        / "immoscout24_v1.mapping.yaml"
    )


# ---------------------------------------------------------------------------
# A synthetic *landlord* form (text + yes/no checkboxes), built the same way a
# real flat landlord form is onboarded: flat PDF -> field spec -> form_builder.
# Replaces the bundled landlord templates the repo no longer ships.
# ---------------------------------------------------------------------------

LANDLORD_SPEC = """\
form: testlandlord_v1
output: unused.pdf
text:
  - {name: t1_name, page: 0, line: [72, 300, 120]}
  - {name: t2_name, page: 0, line: [320, 540, 120]}
  - {name: t1_netto, page: 0, line: [72, 300, 150]}
checkbox:
"""

LANDLORD_MAPPING_HEAD = """\
template:
  id: testlandlord
  version: v1
fields:
  - {name: t1_name, label: "Name", page: 1, tenant: t1, source: profile.tenants.t1.name_vorname, format: text, required: true}
  - {name: t2_name, label: "Name", page: 1, tenant: t2, source: profile.tenants.t2.name_vorname, format: text}
  - {name: t1_netto, label: "Netto", page: 1, tenant: t1, source: profile.tenants.t1.nettoeinkommen_eur, format: euro, review: true}
"""

LANDLORD_DECLS = [
    ("t1", "mietrueckstaende"),
    ("t1", "musikinstrumente"),
    ("t2", "vorstrafen"),
]


@pytest.fixture
def landlord_form(tmp_path: Path) -> tuple[Path, Path]:
    """(fillable template PDF, mapping YAML) for a synthetic landlord form."""
    import pymupdf

    from bewerbungsmappe.form_builder import build_template, load_spec

    flat = tmp_path / "landlord_flat.pdf"
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 90), "Mieterselbstauskunft (synthetisch)", fontsize=12)
    d.save(str(flat))

    spec_txt, mapping_txt = LANDLORD_SPEC, LANDLORD_MAPPING_HEAD
    y = 200
    for tenant, key in LANDLORD_DECLS:
        x = 80 if tenant == "t1" else 330
        for i, ans in enumerate(("nein", "ja")):
            name = f"{tenant}_decl_{key}_{ans}"
            spec_txt += f"  - {{name: {name}, page: 0, center: [{x + 40 * i}, {y}]}}\n"
            mapping_txt += (
                f"  - {{name: {name}, label: '{key} {ans}', page: 1, tenant: {tenant}, "
                f"source: profile.tenants.{tenant}.declarations.{key}, format: check_{ans}, "
                f"review: true}}\n"
            )
        y += 20
    spec_path = tmp_path / "testlandlord_v1.fields.yaml"
    spec_path.write_text(spec_txt)
    template = build_template(load_spec(spec_path), flat, tmp_path / "testlandlord_v1.pdf")
    mapping = tmp_path / "testlandlord_v1.mapping.yaml"
    mapping.write_text(mapping_txt)
    return template, mapping
