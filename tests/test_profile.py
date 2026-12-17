import pytest

from bewerbungsmappe.config import ConfigError
from bewerbungsmappe.profile import load_profile


def test_load_profile_ok(synthetic_root):
    prof = load_profile(synthetic_root / "profile" / "profile.yaml")
    assert prof.tenant("t1").name_vorname == "Muster Erika"
    assert prof.tenant("t2").nettoeinkommen_eur == 3100
    assert prof.household.einziehende_personen == 2


def test_missing_tenant_raises(synthetic_root):
    prof = load_profile(synthetic_root / "profile" / "profile.yaml")
    with pytest.raises(ConfigError):
        prof.tenant("t9")


def test_profile_missing_required_field(tmp_path):
    # name_vorname is required on Tenant
    p = tmp_path / "p.yaml"
    p.write_text("tenants:\n  t1:\n    geburtsdatum: 1990-01-01\n")
    with pytest.raises(ConfigError):
        load_profile(p)
