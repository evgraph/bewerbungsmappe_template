"""End-to-end: run the real CLI against a synthetic data root."""


from pypdf import PdfReader
from typer.testing import CliRunner

from bewerbungsmappe.cli import app

runner = CliRunner()


def test_validate_then_create(synthetic_root, apartment_yaml, monkeypatch):
    monkeypatch.setenv("BEWERBUNGSMAPPE_DATA_ROOT", str(synthetic_root))

    r = runner.invoke(app, ["validate", str(apartment_yaml)])
    assert r.exit_code == 0, r.output

    r = runner.invoke(app, ["create", str(apartment_yaml)])
    assert r.exit_code == 0, r.output

    out = synthetic_root / "output" / "test-app" / "Bewerbungsmappe.pdf"
    assert out.is_file()

    reader = PdfReader(str(out))
    # begleitschreiben(1) + selbstauskunft(3) + schufa(2+2) + msf(1)
    # + payslips t1(3) + t2(3) + id_copies(1+1) = 17
    assert len(reader.pages) == 17


def test_create_refuses_overwrite(synthetic_root, apartment_yaml, monkeypatch):
    monkeypatch.setenv("BEWERBUNGSMAPPE_DATA_ROOT", str(synthetic_root))
    runner.invoke(app, ["create", str(apartment_yaml)])
    r = runner.invoke(app, ["create", str(apartment_yaml)])
    assert r.exit_code == 1
    assert "overwrite" in r.output.lower()
    r = runner.invoke(app, ["create", str(apartment_yaml), "--overwrite"])
    assert r.exit_code == 0, r.output


def test_list_documents(synthetic_root, apartment_yaml, monkeypatch):
    monkeypatch.setenv("BEWERBUNGSMAPPE_DATA_ROOT", str(synthetic_root))
    r = runner.invoke(app, ["list-documents", str(apartment_yaml)])
    assert r.exit_code == 0
    assert "schufa" in r.output
    assert "payslips_tenant1" in r.output
