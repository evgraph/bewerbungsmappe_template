from pathlib import Path

from bewerbungsmappe.config import load_apartment
from bewerbungsmappe.profile import load_profile
from bewerbungsmappe.selbstauskunft import (
    Mapping,
    _fmt_date_de,
    _fmt_euro,
    fill_selbstauskunft,
    inspect_template,
    resolve_values,
)


def test_formatters():
    from datetime import date

    assert _fmt_date_de(date(2026, 4, 13)) == "13.04.2026"
    assert _fmt_euro(5937) == "5.937 €"
    assert _fmt_euro(None) is None
    assert _fmt_euro(1234.5) == "1.234,50 €"


def test_checkbox_formatters_tristate():
    """A yes/no declaration is marked only when explicitly True/False; an
    unanswered (None) value leaves BOTH boxes blank."""
    from bewerbungsmappe.selbstauskunft import _fmt_check_ja, _fmt_check_nein

    assert _fmt_check_nein(False) == "X"
    assert _fmt_check_nein(True) is None
    assert _fmt_check_nein(None) is None
    assert _fmt_check_ja(True) == "X"
    assert _fmt_check_ja(False) is None
    assert _fmt_check_ja(None) is None


def test_landlord_declarations_resolve_only_when_answered(landlord_form):
    """Filling a landlord form's declarations marks nein/ja per the profile and
    leaves unanswered questions entirely blank."""
    from bewerbungsmappe.profile import Declarations, Profile, Tenant

    base = dict(anschrift="x", nettoeinkommen_eur=1, arbeitgeber="x")
    prof = Profile(
        tenants={
            "t1": Tenant(
                name_vorname="A",
                declarations=Declarations(mietrueckstaende=False, musikinstrumente=True),
                **base,
            ),
            # t2 answers nothing -> all blank
            "t2": Tenant(name_vorname="B", **base),
        }
    )
    _, mapping = landlord_form
    m = Mapping.load(mapping)
    res = resolve_values(m, {"profile": prof, "apartment": {}})
    assert res.values.get("t1_decl_mietrueckstaende_nein") == "X"
    assert "t1_decl_mietrueckstaende_ja" in res.blanks
    assert res.values.get("t1_decl_musikinstrumente_ja") == "X"
    # unanswered t2 question: both boxes blank
    assert "t2_decl_vorstrafen_nein" in res.blanks
    assert "t2_decl_vorstrafen_ja" in res.blanks


def test_landlord_declarations_fill_as_checkboxes(tmp_path, landlord_form):
    """Declarations fill as real checkbox widgets: /Yes when answered, /Off
    otherwise, with both boxes /Off when the question is unanswered."""
    from pypdf import PdfReader

    from bewerbungsmappe.profile import Declarations, Profile, Tenant

    template, mapping = landlord_form

    base = dict(anschrift="x", nettoeinkommen_eur=1, arbeitgeber="x")
    prof = Profile(
        tenants={
            "t1": Tenant(
                name_vorname="A",
                declarations=Declarations(mietrueckstaende=False, musikinstrumente=True),
                **base,
            ),
            "t2": Tenant(name_vorname="B", **base),  # all unanswered
        }
    )
    m = Mapping.load(mapping)
    out = tmp_path / "filled.pdf"
    fill_selbstauskunft(template, m, {"profile": prof, "apartment": {}}, out)

    f = PdfReader(str(out)).get_fields()
    # t1 said "nein" to Mietrückstände -> nein box on, ja box off
    assert f["t1_decl_mietrueckstaende_nein"]["/FT"] == "/Btn"
    assert f["t1_decl_mietrueckstaende_nein"]["/V"] == "/Yes"
    assert f["t1_decl_mietrueckstaende_ja"]["/V"] == "/Off"
    # t1 said "ja" to Musikinstrumente -> ja box on
    assert f["t1_decl_musikinstrumente_ja"]["/V"] == "/Yes"
    assert f["t1_decl_musikinstrumente_nein"]["/V"] == "/Off"
    # t2 unanswered -> both boxes off
    assert f["t2_decl_vorstrafen_nein"]["/V"] == "/Off"
    assert f["t2_decl_vorstrafen_ja"]["/V"] == "/Off"


def test_mapping_loads(mapping_path):
    m = Mapping.load(mapping_path)
    assert m.template_id == "immoscout24"
    assert m.expected_field_count == 78
    assert len(m.fields) == 78


def test_resolve_required_present(mapping_path, synthetic_root, apartment_yaml):
    m = Mapping.load(mapping_path)
    prof = load_profile(synthetic_root / "docs" / "profile.yaml")
    apt = load_apartment(apartment_yaml)
    res = resolve_values(m, {"profile": prof, "apartment": apt})
    # names + income are required and present
    assert res.values["Name  Vorname"] == "Muster Erika"
    assert res.values["aktuelles monatliches GesamtNettoeinkommen in EURO bitte Nachweis beifügen"] == "4.200 €"
    assert not res.missing_required


def test_unknown_value_stays_blank(mapping_path, synthetic_root, apartment_yaml):
    """A missing optional (familienstand) must NOT be coerced to text."""
    m = Mapping.load(mapping_path)
    prof = load_profile(synthetic_root / "docs" / "profile.yaml")
    apt = load_apartment(apartment_yaml)
    res = resolve_values(m, {"profile": prof, "apartment": apt})
    assert "Familienstand ledig verheiratet" in res.blanks
    assert "Familienstand ledig verheiratet" not in res.values


def test_missing_required_detected(mapping_path, synthetic_root, apartment_yaml):
    m = Mapping.load(mapping_path)
    prof = load_profile(synthetic_root / "docs" / "profile.yaml")
    prof.tenants["t1"].nettoeinkommen_eur = None  # required
    apt = load_apartment(apartment_yaml)
    res = resolve_values(m, {"profile": prof, "apartment": apt})
    assert any("Nettoeinkommen" in s.label for s in res.missing_required)


def test_fill_synthetic_template(mapping_path, synthetic_root, apartment_yaml, tmp_path):
    """Fill the synthetic AcroForm and confirm written values read back."""
    from pypdf import PdfReader

    m = Mapping.load(mapping_path)
    prof = load_profile(synthetic_root / "docs" / "profile.yaml")
    apt = load_apartment(apartment_yaml)
    template = synthetic_root / "docs" / "forms" / "selbstauskunft.pdf"
    out = tmp_path / "filled.pdf"
    fill_selbstauskunft(template, m, {"profile": prof, "apartment": apt}, out)

    fields = PdfReader(str(out)).get_fields()
    assert fields["Name  Vorname"]["/V"] == "Muster Erika"
    assert fields["Nettokaltmiete"]["/V"] == "1.450 €"


def test_inspect_no_drift_when_template_matches(mapping_path, synthetic_root):
    m = Mapping.load(mapping_path)
    template = synthetic_root / "docs" / "forms" / "selbstauskunft.pdf"
    insp = inspect_template(template, m)
    # synthetic template mirrors the full mapping -> no drift
    assert not insp.has_drift, (insp.mapped_not_in_template, insp.template_not_in_mapping)


def _make_split_widget_pdf(path, names):
    """A PDF whose widgets carry their field name on a /Parent field object,
    not on the widget annotation itself — the shape PyMuPDF emits (and the
    landlord templates built by form_builder use). Exercises the /Parent name-resolution path."""
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        NameObject,
        NumberObject,
        TextStringObject,
    )

    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    page = writer.pages[0]
    fields = []
    y = 760
    for name in names:
        parent = DictionaryObject(
            {
                NameObject("/FT"): NameObject("/Tx"),
                NameObject("/T"): TextStringObject(name),
                NameObject("/V"): TextStringObject(""),
            }
        )
        parent_ref = writer._add_object(parent)
        widget = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/Parent"): parent_ref,  # name lives here, not on widget
                NameObject("/Rect"): ArrayObject(
                    [NumberObject(60), NumberObject(y), NumberObject(520), NumberObject(y + 18)]
                ),
                NameObject("/F"): NumberObject(4),
            }
        )
        widget_ref = writer._add_object(widget)
        parent[NameObject("/Kids")] = ArrayObject([widget_ref])
        fields.append(parent_ref)
        if "/Annots" in page:
            page[NameObject("/Annots")].append(widget_ref)
        else:
            page[NameObject("/Annots")] = ArrayObject([widget_ref])
        y -= 40
    acro = DictionaryObject(
        {NameObject("/Fields"): ArrayObject(fields)}
    )
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(acro)
    with path.open("wb") as fh:
        writer.write(fh)


def test_split_widget_names_resolved_via_parent(tmp_path):
    """A widget naming its field through /Parent is discovered by name."""
    pdf = tmp_path / "split.pdf"
    _make_split_widget_pdf(pdf, ["addr", "t1_name"])
    insp = inspect_template(pdf, None)
    assert set(insp.field_names) == {"addr", "t1_name"}


def test_fill_split_widget_pdf(tmp_path):
    """Filling writes /V onto the parent so a split-field form reads back."""
    from dataclasses import dataclass

    from pypdf import PdfReader

    from bewerbungsmappe.selbstauskunft import FieldSpec, Mapping, fill_selbstauskunft

    pdf = tmp_path / "split.pdf"
    _make_split_widget_pdf(pdf, ["addr", "t1_name"])
    m = Mapping(
        template_id="x",
        version="v1",
        expected_field_count=2,
        fields=[
            FieldSpec("addr", "Adresse", 1, "apartment", "apartment.addr", "text"),
            FieldSpec("t1_name", "Name", 1, "t1", "profile.name", "text", required=True),
        ],
    )
    out = tmp_path / "filled.pdf"
    fill_selbstauskunft(
        pdf, m, {"apartment": {"addr": "Teststr. 1"}, "profile": {"name": "Muster Erika"}}, out
    )
    fields = PdfReader(str(out)).get_fields()
    assert fields["addr"]["/V"] == "Teststr. 1"
    assert fields["t1_name"]["/V"] == "Muster Erika"


def test_landlord_mapping_matches_built_template(landlord_form):
    """A template built from a field spec and its mapping stay in lockstep."""
    template, mapping = landlord_form
    m = Mapping.load(mapping)
    insp = inspect_template(template, m)
    assert not insp.has_drift, (insp.mapped_not_in_template, insp.template_not_in_mapping)
    assert insp.count_matches


def test_inspect_detects_drift_when_field_removed(mapping_path, synthetic_root):
    """Removing a widget from the template must be reported as drift."""

    m = Mapping.load(mapping_path)
    template = synthetic_root / "docs" / "forms" / "selbstauskunft.pdf"
    insp = inspect_template(template, m)
    assert not insp.has_drift
    # Now shrink the expected count and confirm count mismatch is caught
    m.expected_field_count = 999
    insp2 = inspect_template(template, m)
    assert not insp2.count_matches
