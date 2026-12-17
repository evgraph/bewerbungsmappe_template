"""Form builder: field specs reproduce the committed templates exactly."""

import pytest

from bewerbungsmappe.form_builder import (
    SpecError,
    build_template,
    dump_widgets,
    load_spec,
    missing_widgets,
    strip_widgets,
)
from bewerbungsmappe.paths import DEFAULT_DATA_ROOT, forms_dir
from bewerbungsmappe.selbstauskunft import Mapping

# The landlord forms YOU added under docs/forms/ (none in a fresh clone).
SPECS = sorted(forms_dir(DEFAULT_DATA_ROOT).glob("*.fields.yaml"))


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_spec_rebuilds_committed_template(spec_path, tmp_path):
    spec = load_spec(spec_path)
    committed = spec.output_path
    if not committed.is_file():
        pytest.skip(f"{spec.output} not built in this checkout")
    flat = strip_widgets(committed, tmp_path / "flat.pdf")
    assert dump_widgets(flat) == []
    rebuilt = build_template(spec, flat, tmp_path / "rebuilt.pdf")
    key = lambda d: d["name"]
    a, b = sorted(dump_widgets(committed), key=key), sorted(dump_widgets(rebuilt), key=key)
    assert [x["name"] for x in a] == [x["name"] for x in b]
    for x, y in zip(a, b):
        assert (x["kind"], x["page"], x["fontsize"]) == (y["kind"], y["page"], y["fontsize"])
        assert max(abs(p - q) for p, q in zip(x["rect"], y["rect"])) < 0.01, x["name"]
    assert missing_widgets(spec, rebuilt) == []


@pytest.mark.parametrize("spec_path", SPECS, ids=lambda p: p.stem)
def test_every_mapped_field_has_a_widget(spec_path):
    spec = load_spec(spec_path)
    mp = spec.output_path.parent / f"{spec.form}.mapping.yaml"
    if not mp.is_file():
        pytest.skip(f"no mapping yet for {spec.form}")
    mapping = Mapping.load(mp)
    assert {f.name for f in mapping.fields} <= set(spec.names)


def test_synthetic_form_round_trip(landlord_form, tmp_path):
    """Strip the widgets off a built form and rebuild it: identical widgets."""
    template, _ = landlord_form
    spec = load_spec(template.parent / "testlandlord_v1.fields.yaml")
    flat = strip_widgets(template, tmp_path / "flat.pdf")
    rebuilt = build_template(spec, flat, tmp_path / "rebuilt.pdf")
    key = lambda d: d["name"]
    assert sorted(dump_widgets(template), key=key) == sorted(dump_widgets(rebuilt), key=key)
    assert missing_widgets(spec, rebuilt) == []


def test_geometry_helpers(tmp_path):
    p = tmp_path / "s.fields.yaml"
    p.write_text(
        "form: x_v1\noutput: x.pdf\n"
        "text:\n  - {name: a, page: 0, line: [100, 200, 300]}\n"
        "checkbox:\n  - {name: b, page: 0, center: [50, 60]}\n"
    )
    s = load_spec(p)
    assert s.widgets[0].rect == (101.5, 287.0, 198.5, 299.2)
    assert s.widgets[1].rect == pytest.approx((46.4, 56.4, 53.6, 63.6))


@pytest.mark.parametrize(
    "body",
    [
        "text:\n  - {name: a, page: 0}\n",                                   # no geometry
        "text:\n  - {name: a, page: 0, rect: [1,2,3,4], line: [1,2,3]}\n",   # two geometries
        "text:\n  - {name: a, page: 0, rect: [5,5,1,1]}\n",                  # empty rect
        (
            "text:\n  - {name: a, page: 0, rect: [1,1,5,5]}\n"
            "  - {name: a, page: 0, rect: [1,1,5,5]}\n"
        ),                                                                   # duplicate
    ],
)
def test_bad_specs_rejected(tmp_path, body):
    p = tmp_path / "s.fields.yaml"
    p.write_text("form: x_v1\noutput: x.pdf\n" + body)
    with pytest.raises(SpecError):
        load_spec(p)
