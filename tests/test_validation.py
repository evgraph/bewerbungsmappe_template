
from bewerbungsmappe.config import load_apartment
from bewerbungsmappe.manifest import build_manifest
from bewerbungsmappe.profile import load_profile
from bewerbungsmappe.selbstauskunft import Mapping
from bewerbungsmappe.validation import validate_all


def _inputs(synthetic_root, apartment_yaml, mapping_path):
    prof = load_profile(synthetic_root / "profile" / "profile.yaml")
    apt = load_apartment(apartment_yaml)
    manifest = build_manifest(apt, synthetic_root, prof)
    mapping = Mapping.load(mapping_path)
    template = (
        synthetic_root / "templates" / "selbstauskunft.pdf"
    )
    output = synthetic_root / "output" / apt.application_id / apt.output_filename
    return prof, apt, manifest, mapping, template, output


def test_validation_passes_on_complete_root(synthetic_root, apartment_yaml, mapping_path):
    prof, apt, manifest, mapping, template, output = _inputs(
        synthetic_root, apartment_yaml, mapping_path
    )
    res = validate_all(prof, apt, manifest, mapping, template, output)
    # Template drift (synthetic subset) is a *warning*, not an error:
    assert res.ok, res.errors


def test_missing_schufa_is_error(synthetic_root, apartment_yaml, mapping_path):
    for p in (synthetic_root / "profile" / "schufa").glob("*.pdf"):
        p.unlink()
    prof, apt, manifest, mapping, template, output = _inputs(
        synthetic_root, apartment_yaml, mapping_path
    )
    res = validate_all(prof, apt, manifest, mapping, template, output)
    assert not res.ok
    assert any("schufa" in e.lower() for e in res.errors)


def test_missing_required_income_is_error(synthetic_root, apartment_yaml, mapping_path):
    prof, apt, manifest, mapping, template, output = _inputs(
        synthetic_root, apartment_yaml, mapping_path
    )
    prof.tenants["t2"].nettoeinkommen_eur = None
    res = validate_all(prof, apt, manifest, mapping, template, output)
    assert not res.ok
    assert any("Nettoeinkommen" in e for e in res.errors)


def test_errors_contain_no_sensitive_values(synthetic_root, apartment_yaml, mapping_path):
    prof, apt, manifest, mapping, template, output = _inputs(
        synthetic_root, apartment_yaml, mapping_path
    )
    prof.tenants["t1"].nettoeinkommen_eur = None
    res = validate_all(prof, apt, manifest, mapping, template, output)
    joined = " ".join(res.errors)
    # the actual income value must never leak; label is fine
    assert "4200" not in joined and "3100" not in joined
