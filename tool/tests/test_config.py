import pytest

from bewerbungsmappe.config import ConfigError, load_apartment, resolve_data_root


def test_load_apartment_ok(apartment_yaml):
    apt = load_apartment(apartment_yaml)
    assert apt.application_id == "test-app"
    assert apt.documents.account_statements is False
    assert apt.documents.selbstauskunft is True


def test_apartment_rejects_unsafe_id(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("application_id: 'a/b'\n")
    with pytest.raises(ConfigError):
        load_apartment(p)


def test_resolve_data_root_env(monkeypatch, synthetic_root):
    monkeypatch.setenv("BEWERBUNGSMAPPE_DATA_ROOT", str(synthetic_root))
    assert resolve_data_root() == synthetic_root


def test_resolve_data_root_missing(monkeypatch):
    monkeypatch.delenv("BEWERBUNGSMAPPE_DATA_ROOT", raising=False)
    monkeypatch.setattr("bewerbungsmappe.config.SETTINGS_PATH", pytest.importorskip("pathlib").Path("/nonexistent/x.yaml"))
    monkeypatch.setattr("bewerbungsmappe.config.DEFAULT_DATA_ROOT", pytest.importorskip("pathlib").Path("/nonexistent/my"))
    with pytest.raises(ConfigError):
        resolve_data_root()


def test_resolve_data_root_defaults_to_my(monkeypatch, tmp_path):
    """With nothing configured, the repo's my/ folder is the data root."""
    monkeypatch.delenv("BEWERBUNGSMAPPE_DATA_ROOT", raising=False)
    monkeypatch.setattr("bewerbungsmappe.config.SETTINGS_PATH", tmp_path / "none.yaml")
    my = tmp_path / "my"
    my.mkdir()
    monkeypatch.setattr("bewerbungsmappe.config.DEFAULT_DATA_ROOT", my)
    assert resolve_data_root() == my


def test_resolve_data_root_nonexistent_path():
    with pytest.raises(ConfigError):
        resolve_data_root("/definitely/not/here/xyz")
