"""order_preset selects a named document order; nothing is dropped silently."""

import pytest

from bewerbungsmappe.config import ApartmentConfig, ConfigError, load_apartment
from bewerbungsmappe.documents import ORDER_PRESETS
from bewerbungsmappe.manifest import _effective_order, unordered_categories

PER_TENANT_DOCS = {
    "begleitschreiben": False,
    "selbstauskunft": True,
    "schufa": False,
    "id_copies": False,
    "mietschuldenfreiheit": True,
    "payslips_tenant1": True,
    "payslips_tenant2": True,
    "id_copies_tenant1": True,
    "anmeldung_tenant1": True,
    "schufa_tenant1": True,
    "employment_contract_tenant1": True,
    "id_copies_tenant2": True,
    "schufa_tenant2": True,
    "employment_contract_tenant2": True,
    "haustier_nachweise": True,
}


def test_per_tenant_blocks_matches_handwritten_order():
    """The preset reproduces the order lists previously copied by hand."""
    apt = ApartmentConfig(
        application_id="x", order_preset="per_tenant_blocks", documents=PER_TENANT_DOCS
    )
    assert _effective_order(apt) == [
        "selbstauskunft",
        "mietschuldenfreiheit",
        "id_copies_tenant1",
        "anmeldung_tenant1",
        "schufa_tenant1",
        "payslips_tenant1",
        "employment_contract_tenant1",
        "id_copies_tenant2",
        "schufa_tenant2",
        "payslips_tenant2",
        "employment_contract_tenant2",
        "haustier_nachweise",
    ]
    assert unordered_categories(apt) == []


def test_default_preset_equals_no_preset():
    a = ApartmentConfig(application_id="x")
    b = ApartmentConfig(application_id="x", order_preset="default")
    assert _effective_order(a) == _effective_order(b)


def test_enabled_but_unordered_is_reported():
    # combined `schufa`/`id_copies` default to on but are not in the preset
    apt = ApartmentConfig(application_id="x", order_preset="per_tenant_blocks")
    assert set(unordered_categories(apt)) == {"schufa", "id_copies"}


def test_order_and_preset_are_exclusive(tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text("application_id: x\norder: [schufa]\norder_preset: per_tenant_blocks\n")
    with pytest.raises(ConfigError):
        load_apartment(p)


def test_unknown_preset_rejected(tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text("application_id: x\norder_preset: by_colour\n")
    with pytest.raises(ConfigError):
        load_apartment(p)


def test_presets_only_name_known_categories():
    from bewerbungsmappe.config import DocumentToggles

    known = set(DocumentToggles.model_fields)
    for name, order in ORDER_PRESETS.items():
        assert set(order) <= known, name


def test_photo_follows_the_cover_letter_in_every_order():
    for name, order in ORDER_PRESETS.items():
        assert order.index("photo") == order.index("begleitschreiben") + 1, name
