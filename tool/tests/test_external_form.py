"""Landlord's own fillable form: describe -> skeleton mapping -> fill."""

import sys
from pathlib import Path

import pymupdf
import yaml
from pypdf import PdfReader

from bewerbungsmappe.external_form import describe_fields, skeleton_mapping

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import fill_external_form


def _landlord_form(path: Path) -> None:
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 100), "Name, Vorname", fontsize=10)
    p.insert_text((72, 130), "Nettokaltmiete", fontsize=10)
    p.insert_text((72, 160), "Haustiere", fontsize=10)
    for name, y in (("Text1", 90), ("Text2", 120)):
        w = pymupdf.Widget()
        w.field_name, w.field_type = name, pymupdf.PDF_WIDGET_TYPE_TEXT
        w.rect = pymupdf.Rect(200, y, 400, y + 14)
        p.add_widget(w)
    w = pymupdf.Widget()
    w.field_name, w.field_type = "Check1", pymupdf.PDF_WIDGET_TYPE_CHECKBOX
    w.rect, w.field_value = pymupdf.Rect(200, 150, 210, 160), False
    p.add_widget(w)
    d.save(str(path))


def test_describe_and_skeleton(tmp_path):
    form = tmp_path / "Bogen_blanko.pdf"
    _landlord_form(form)
    fs = {f.name: f for f in describe_fields(form)}
    assert fs["Text1"].label == "Name, Vorname"
    assert fs["Text2"].label == "Nettokaltmiete"
    assert fs["Check1"].kind == "checkbox"
    assert not any(f.has_value for f in fs.values())
    data = yaml.safe_load(skeleton_mapping(list(fs.values()), "acme", "v1"))
    assert data["template"]["expected_field_count"] == 3
    assert all(f["source"] is None for f in data["fields"])


def test_fill_end_to_end(tmp_path, synthetic_root, apartment_yaml, capsys):
    form = tmp_path / "Bogen_blanko.pdf"
    _landlord_form(form)
    mp = tmp_path / "acme_v1.mapping.yaml"
    assert fill_external_form.main(["fields", str(form), "--mapping-out", str(mp)]) == 0
    m = yaml.safe_load(mp.read_text())
    src = {"Text1": ("profile.tenants.t1.name_vorname", "text"),
           "Text2": ("apartment.nettokaltmiete_eur", "euro")}
    for f in m["fields"]:
        if f["name"] in src:
            f["source"], f["format"] = src[f["name"]]
    mp.write_text(yaml.safe_dump(m, allow_unicode=True))

    out = tmp_path / "out.pdf"
    rc = fill_external_form.main(["fill", str(form), "--mapping", str(mp), "--apartment",
                                  str(apartment_yaml), "--data-root", str(synthetic_root),
                                  "--out", str(out)])
    assert rc == 0
    vals = {k: v.get("/V") for k, v in PdfReader(str(out)).get_fields().items()}
    assert vals["Text1"] == "Muster Erika"
    assert vals["Text2"] == "1.450 €"
    assert vals["Check1"] in (None, "/Off")          # unmapped -> blank, never inferred
    # second run refuses to overwrite
    assert fill_external_form.main(["fill", str(form), "--mapping", str(mp), "--apartment",
                                    str(apartment_yaml), "--data-root", str(synthetic_root),
                                    "--out", str(out)]) == 2
