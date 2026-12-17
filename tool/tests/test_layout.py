"""The docs/ + applications/ layout: init creates it, lookups stay in the right folders."""

import yaml
from typer.testing import CliRunner

from bewerbungsmappe.cli import _find_template, app
from bewerbungsmappe.paths import DOCUMENT_FOLDERS, REPO_ROOT, TOOL_DIR


def test_repo_layout_constants():
    assert (TOOL_DIR / "src" / "bewerbungsmappe" / "paths.py").is_file()
    assert (REPO_ROOT / "pyproject.toml").is_file()


def test_init_creates_layout_and_never_overwrites(tmp_path):
    root = tmp_path / "data"
    r = CliRunner().invoke(app, ["init", "--tenant", "Erika", "--tenant", "Max",
                                 "--data-root", str(root)])
    assert r.exit_code == 0, r.output
    for cat in DOCUMENT_FOLDERS:
        assert (root / "docs" / cat).is_dir()
        assert (root / "docs" / "_originals" / cat).is_dir()
    assert (root / "docs" / "payslips" / "erika").is_dir()
    assert (root / "docs" / "_originals" / "payslips" / "max").is_dir()
    for d in ("docs/forms", "applications"):
        assert (root / d).is_dir()
    prof = yaml.safe_load((root / "docs" / "profile.yaml").read_text())
    assert prof["tenants"]["t1"]["payslip_dir"] == "erika"
    assert prof["tenants"]["t2"]["doc_slug"] == "max"
    assert (root / "docs" / "redaction.yaml").is_file()

    (root / "docs" / "profile.yaml").write_text("mine")
    r2 = CliRunner().invoke(app, ["init", "--data-root", str(root)])
    assert r2.exit_code == 0
    assert (root / "docs" / "profile.yaml").read_text() == "mine"
    assert "nothing changed" in r2.output


def test_template_only_from_forms(tmp_path):
    """A filled Selbstauskunft or a package in applications/ is never the template."""
    from tests.conftest import _blank_pdf

    root = tmp_path / "data"
    for d in ("applications/x/package", "docs/forms"):
        (root / d).mkdir(parents=True)
    _blank_pdf(root / "applications" / "x" / "Selbstauskunft_ausgefuellt.pdf")
    _blank_pdf(root / "applications" / "x" / "package" / "Selbstauskunft_filled.pdf")
    assert _find_template(root) is None
    _blank_pdf(root / "docs" / "forms" / "selbstauskunft.pdf")
    assert _find_template(root) == root / "docs" / "forms" / "selbstauskunft.pdf"


def test_forms_folder_is_never_a_document_source(tmp_path):
    """docs/forms/ lives inside docs/ but never feeds a package or the leak check."""
    from tests.conftest import _blank_pdf

    from bewerbungsmappe.documents import DocumentResolver
    from bewerbungsmappe.profile_redaction import verify_tree

    docs = tmp_path / "docs"
    (docs / "forms").mkdir(parents=True)
    _blank_pdf(docs / "forms" / "Kontoauszug_template.pdf")
    item = DocumentResolver(docs).resolve_glob("account_statements", ["*Kontoauszug*.pdf"])
    assert item.paths == []
    assert verify_tree(docs) == []
