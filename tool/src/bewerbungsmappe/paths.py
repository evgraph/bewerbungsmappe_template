"""Where things live. The repo has two halves:

    <repo>/tool/   the generator — code, built-in templates, examples. Don't edit.
    <repo>/my/     everything personal — gitignored, edited by the user:

        my/profile.yaml                    the one source of truth about you
        my/documents/<category>/           redacted copies packages are built from
        my/documents/_originals/<category>/  unredacted originals (never selected)
        my/documents/redaction.yaml        what redact_profile.py does to each original
        my/forms/                          ImmoScout PDF (selbstauskunft.pdf) and
                                           landlord forms you add: <id>.fields.yaml,
                                           <id>.mapping.yaml, built <id>.pdf
        my/applications/<date_slug>/       one folder per flat:
            apartment.yaml                 the flat's facts (you write it)
            exposé, landlord forms, signed forms (you collect them)
            package/                       what `create` generates — never edit

``my/`` is the default data root. It can live elsewhere: pass ``--data-root``,
set ``BEWERBUNGSMAPPE_DATA_ROOT`` or ``data_root:`` in
``~/.config/bewerbungsmappe/settings.yaml`` — the layout inside stays the same.
"""

from __future__ import annotations

from pathlib import Path

# tool/src/bewerbungsmappe/paths.py -> parents: bewerbungsmappe, src, tool, <repo>
REPO_ROOT = Path(__file__).resolve().parents[3]
TOOL_DIR = REPO_ROOT / "tool"
TEMPLATES_DIR = TOOL_DIR / "templates"              # cover-letter template + CSS
BUILTIN_FORMS_DIR = TEMPLATES_DIR / "selbstauskunft"  # shipped mappings (ImmoScout24)
EXAMPLES_DIR = TOOL_DIR / "examples"
DEFAULT_DATA_ROOT = REPO_ROOT / "my"

PROFILE_FILE = "profile.yaml"
DOCUMENTS = "documents"
ORIGINALS = "_originals"
FORMS = "forms"
APPLICATIONS = "applications"
PACKAGE = "package"                                  # per application folder
DEFAULT_SELBSTAUSKUNFT_PDF = "selbstauskunft.pdf"   # the ImmoScout24 form, in my/forms/

# Document categories (folders under documents/ and documents/_originals/)
DOCUMENT_FOLDERS = (
    "passports",
    "schufa",
    "mietschuldenfreiheit",
    "anmeldung",
    "work_contract",
    "haustier",
    "payslips",
)


def profile_path(root: Path) -> Path:
    return root / PROFILE_FILE


def documents_dir(root: Path) -> Path:
    return root / DOCUMENTS


def originals_dir(root: Path) -> Path:
    return root / DOCUMENTS / ORIGINALS


def forms_dir(root: Path) -> Path:
    return root / FORMS


def package_dir(apartment_yaml: Path) -> Path:
    """Where `create` writes a flat's package: next to its apartment.yaml."""
    return Path(apartment_yaml).resolve().parent / PACKAGE


def form_search_dirs(root: Path | None) -> list[Path]:
    """Where form files are looked up: the user's forms first, then built-ins."""
    dirs = [forms_dir(root)] if root is not None else []
    return dirs + [BUILTIN_FORMS_DIR]


def find_form_file(root: Path | None, filename: str) -> Path | None:
    for d in form_search_dirs(root):
        p = d / filename
        if p.is_file():
            return p
    return None
