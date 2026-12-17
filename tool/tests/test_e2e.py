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

    out = apartment_yaml.parent / "package" / "Bewerbungsmappe.pdf"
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


def test_photo_goes_right_after_the_cover_letter(synthetic_root, apartment_yaml, monkeypatch):
    """documents.photo puts docs/photo/* (JPG here) on page 2, after the letter."""
    import yaml
    from PIL import Image

    monkeypatch.setenv("BEWERBUNGSMAPPE_DATA_ROOT", str(synthetic_root))
    photo_dir = synthetic_root / "docs" / "photo"
    photo_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (600, 400), (120, 160, 200)).save(photo_dir / "Wir_beide.jpg")
    (photo_dir / ".gitkeep").write_text("")  # never treated as a document
    cfg = yaml.safe_load(apartment_yaml.read_text())
    cfg["documents"]["photo"] = True
    apartment_yaml.write_text(yaml.safe_dump(cfg))

    r = runner.invoke(app, ["create", str(apartment_yaml)])
    assert r.exit_code == 0, r.output
    reader = PdfReader(str(apartment_yaml.parent / "package" / "Bewerbungsmappe.pdf"))
    assert len(reader.pages) == 18                      # 17 + the photo
    assert not reader.pages[1].extract_text().strip()   # page 2 = the image


def test_photo_on_but_folder_missing_is_an_error(synthetic_root, apartment_yaml, monkeypatch):
    import yaml

    monkeypatch.setenv("BEWERBUNGSMAPPE_DATA_ROOT", str(synthetic_root))
    cfg = yaml.safe_load(apartment_yaml.read_text())
    cfg["documents"]["photo"] = True
    apartment_yaml.write_text(yaml.safe_dump(cfg))
    r = runner.invoke(app, ["validate", str(apartment_yaml)])
    assert r.exit_code == 1
    assert "docs/photo/" in r.output


def test_example_application_builds(synthetic_root, tmp_path, monkeypatch):
    """The shipped example application stays valid and builds a full package."""
    import shutil

    from PIL import Image

    from bewerbungsmappe.config import load_apartment
    from bewerbungsmappe.manifest import unordered_categories
    from bewerbungsmappe.paths import REPO_ROOT
    from tests.conftest import _blank_pdf

    example = next((REPO_ROOT / "applications").glob("_example_*/apartment.yaml"))
    apt = load_apartment(example)
    assert unordered_categories(apt) == []

    docs = synthetic_root / "docs"
    (docs / "anmeldung").mkdir(parents=True, exist_ok=True)
    for n in ("Erika", "Max"):
        _blank_pdf(docs / "anmeldung" / f"Meldebescheinigung_{n}.pdf")
    (docs / "photo").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (600, 400)).save(docs / "photo" / "Wir.jpg")

    flat = tmp_path / "applications" / "2026-12-01_musterallee-10"
    flat.mkdir(parents=True)
    shutil.copy(example, flat / "apartment.yaml")
    monkeypatch.setenv("BEWERBUNGSMAPPE_DATA_ROOT", str(synthetic_root))
    r = runner.invoke(app, ["create", str(flat / "apartment.yaml")])
    assert r.exit_code == 0, r.output
    out = flat / "package" / apt.output_filename
    # letter 1 + photo 1 + Selbstauskunft 3 + MSF 1
    # + per tenant: ID 1 + Anmeldung 1 + SCHUFA 2 + payslips 3  (x2)
    assert len(PdfReader(str(out)).pages) == 6 + 2 * 7
