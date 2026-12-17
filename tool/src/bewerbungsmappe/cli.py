"""Command-line interface.

Commands: init, validate, create, list-documents, inspect-template.
Exit codes: 0 = success, 1 = validation/assembly error, 2 = usage/config error.
No sensitive document values are printed by any command.
"""

from __future__ import annotations

import logging
from pathlib import Path

import typer

# Some real templates have broken object pointers; pypdf logs a benign
# "Ignoring wrong pointing object" for each. Silence that noise so CLI output
# stays readable (the objects are genuinely ignorable here).
logging.getLogger("pypdf").setLevel(logging.ERROR)

from .config import ConfigError, load_apartment, resolve_data_root
from .manifest import build_manifest
from .merge import AssemblySection, OutputExistsError, assemble
from .paths import (
    APPLICATIONS,
    DOCS,
    REDACTION_FILE,
    applications_dir,
    redaction_path,
    BUILTIN_FORMS_DIR,
    DEFAULT_DATA_ROOT,
    DEFAULT_SELBSTAUSKUNFT_PDF,
    DOCUMENT_FOLDERS,
    EXAMPLES_DIR,
    FORMS,
    PROFILE_FILE,
    TEMPLATES_DIR,
    documents_dir,
    find_form_file,
    forms_dir,
    originals_dir,
    package_dir,
    profile_path,
)
from .profile import load_profile
from .selbstauskunft import Mapping, fill_selbstauskunft, inspect_template

app = typer.Typer(
    add_completion=False,
    help="Assemble a German apartment rental application (Bewerbungsmappe).",
)

DEFAULT_TEMPLATE_ID = "immoscout24_v1"
DEFAULT_MAPPING = BUILTIN_FORMS_DIR / f"{DEFAULT_TEMPLATE_ID}.mapping.yaml"


def _mapping_for(apt, root: Path | None) -> Path:
    """The Selbstauskunft mapping for this application: the one named in the
    apartment config (looked up in docs/forms/, then the built-ins), else the
    generic ImmoScout24 one."""
    tid = getattr(apt, "selbstauskunft_template", None) or DEFAULT_TEMPLATE_ID
    path = find_form_file(root, f"{tid}.mapping.yaml")
    if path is None:
        raise ConfigError(
            f"Unknown selbstauskunft_template '{tid}': {tid}.mapping.yaml not in "
            f"{FORMS}/ (add the landlord form first)"
        )
    return path


def _pet_form(apt, root: Path | None) -> tuple[Mapping, Path] | None:
    """(mapping, fillable template) for the pet-permission request, when the
    application enables `haustierantrag`. Both live in docs/forms/ as
    <haustierantrag_template>.pdf / .mapping.yaml."""
    if not apt.documents.haustierantrag:
        return None
    tid = apt.haustierantrag_template
    if not tid:
        raise ConfigError("documents.haustierantrag is on but haustierantrag_template is not set")
    found = [find_form_file(root, f"{tid}{ext}") for ext in (".mapping.yaml", ".pdf")]
    if None in found:
        raise ConfigError(f"Unknown haustierantrag_template '{tid}': not found in {FORMS}/")
    return Mapping.load(found[0]), found[1]


def _echo_err(msg: str) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)


def _safe_stem(stem: str, seen: set[str]) -> str:
    """A redacted-copy filename stem with any embedded IBAN removed and made
    unique. Source files like 'Umsatzdetails_DE02…2051_20260101' would otherwise
    leak the IBAN via the temp filename."""
    import re

    cleaned = re.sub(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", "IBAN", stem)
    cleaned = cleaned.strip() or "document"
    name = cleaned
    i = 2
    while name in seen:
        name = f"{cleaned}_{i}"
        i += 1
    seen.add(name)
    return name


def _load_inputs(apartment: Path, data_root: Path | None):
    root = resolve_data_root(data_root)
    apt = load_apartment(apartment)
    path = profile_path(root)
    if not path.is_file():
        # fall back to a profile next to the apartment config
        alt = apartment.parent / PROFILE_FILE
        path = alt if alt.is_file() else path
    profile = load_profile(path)
    return root, apt, profile


def _find_template(root: Path, template_id: str | None = None) -> Path | None:
    """The fillable PDF for this application's Selbstauskunft. Only forms/ is
    searched — never applications/, which holds filled forms and packages."""
    if template_id and template_id != DEFAULT_TEMPLATE_ID:
        found = find_form_file(root, f"{template_id}.pdf")
        if found:
            return found
    for cand in (
        forms_dir(root) / DEFAULT_SELBSTAUSKUNFT_PDF,
        forms_dir(root) / "mieterselbstauskunft_immoscout24.pdf",
    ):
        if cand.is_file():
            return cand
    return None


@app.command()
def init(
    tenant: list[str] = typer.Option(
        None, "--tenant", help="Applicant first name, once per applicant (folder slugs)."
    ),
    data_root: Path | None = typer.Option(
        None, help="Folder to create docs/ and applications/ in (default: the repo, or $BEWERBUNGSMAPPE_DATA_ROOT)."
    ),
):
    """Create your folders (docs/, applications/) with their layout and starter files.

    Never overwrites anything that already exists."""
    import os
    import re
    import shutil

    from .config import ENV_DATA_ROOT

    root = Path(data_root or os.environ.get(ENV_DATA_ROOT) or DEFAULT_DATA_ROOT).expanduser()
    slugs = [re.sub(r"[^a-z0-9_-]", "", t.lower()) for t in (tenant or [])]
    if not slugs and profile_path(root).is_file():
        # re-run: take the payslip folders the existing profile already names
        import yaml

        try:
            tenants = (yaml.safe_load(profile_path(root).read_text()) or {}).get("tenants") or {}
            slugs = [str(t["payslip_dir"]) for t in tenants.values() if t.get("payslip_dir")]
        except Exception:
            slugs = []
    if not slugs and not profile_path(root).is_file():
        slugs = ["tenant1", "tenant2"]
    made: list[str] = []

    def mk(p: Path) -> None:
        if not p.exists():
            p.mkdir(parents=True)
            made.append(str(p.relative_to(root)) + "/")

    for base in (documents_dir(root), originals_dir(root)):
        for cat in DOCUMENT_FOLDERS:
            mk(base / cat)
        for slug in slugs:
            mk(base / "payslips" / slug)
    for d in (forms_dir(root), applications_dir(root)):
        mk(d)

    prof = profile_path(root)
    if not prof.exists():
        text = (EXAMPLES_DIR / "profile.example.yaml").read_text()
        # point each tenant's document folders at its slug (t1, t2 in order)
        for old, new in zip(("erika", "max"), slugs):
            text = re.sub(rf'(payslip_dir|doc_slug): "{old}"', rf'\1: "{new}"', text)
        prof.write_text(text)
        made.append(f"{DOCS}/{PROFILE_FILE}  (from the example — replace every value with yours)")
    red = redaction_path(root)
    if not red.exists():
        shutil.copy(EXAMPLES_DIR / "redaction.example.yaml", red)
        made.append(f"{DOCS}/{REDACTION_FILE}  (from the example)")

    typer.echo(f"data folder: {root}")
    for m in made:
        typer.echo(f"  + {m}")
    if not made:
        typer.echo("  (everything already there — nothing changed)")
    typer.echo(
        "\nnext:\n"
        f"  1. fill in {DOCS}/{PROFILE_FILE}\n"
        f"  2. originals into {DOCS}/_originals/<category>/, then "
        "python tool/scripts/redact_profile.py\n"
        f"  3. ImmoScout24 Selbstauskunft PDF -> {DOCS}/{FORMS}/{DEFAULT_SELBSTAUSKUNFT_PDF}, then "
        "bewerbungsmappe inspect-template\n"
        f"  4. one folder per flat: {APPLICATIONS}/<date>_<street>/apartment.yaml"
    )


@app.command()
def validate(
    apartment: Path = typer.Argument(..., help="Path to apartment YAML config."),
    data_root: Path | None = typer.Option(None, help="Override the data root."),
    payslips: int = typer.Option(3, help="Payslip periods required per tenant."),
):
    """Validate profile, apartment config, documents, and template mapping."""
    from .validation import validate_all

    try:
        root, apt, profile = _load_inputs(apartment, data_root)
    except ConfigError as e:
        _echo_err(f"Config error: {e}")
        raise typer.Exit(2)

    try:
        mapping = Mapping.load(_mapping_for(apt, root))
    except ConfigError as e:
        _echo_err(f"Config error: {e}")
        raise typer.Exit(2)
    manifest = build_manifest(apt, root, profile, payslip_count=payslips)
    template = _find_template(root, apt.selbstauskunft_template)
    output = package_dir(apartment) / apt.output_filename

    result = validate_all(profile, apt, manifest, mapping, template, output)
    try:
        pet = _pet_form(apt, root)
    except ConfigError as e:
        _echo_err(f"Config error: {e}")
        raise typer.Exit(2)
    if pet:
        from .validation import validate_selbstauskunft

        result.extend(
            validate_selbstauskunft(profile, apt, pet[0], pet[1], label="Haustierantrag")
        )

    for w in result.warnings:
        typer.secho(f"WARN  {w}", fg=typer.colors.YELLOW)
    for e in result.errors:
        typer.secho(f"ERROR {e}", fg=typer.colors.RED)

    if result.ok:
        typer.secho("✓ validation passed", fg=typer.colors.GREEN)
        raise typer.Exit(0)
    typer.secho(f"✗ {len(result.errors)} error(s)", fg=typer.colors.RED)
    raise typer.Exit(1)


@app.command()
def create(
    apartment: Path = typer.Argument(..., help="Path to apartment YAML config."),
    data_root: Path | None = typer.Option(None, help="Override the data root."),
    payslips: int = typer.Option(3, help="Payslip periods required per tenant."),
    overwrite: bool = typer.Option(False, help="Replace an existing output PDF."),
    no_redact: bool = typer.Option(
        False, "--no-redact", help="Do not mask IBANs in source documents."
    ),
):
    """Validate, generate documents, and assemble the final PDF."""
    from .validation import validate_all

    try:
        root, apt, profile = _load_inputs(apartment, data_root)
    except ConfigError as e:
        _echo_err(f"Config error: {e}")
        raise typer.Exit(2)

    try:
        mapping = Mapping.load(_mapping_for(apt, root))
    except ConfigError as e:
        _echo_err(f"Config error: {e}")
        raise typer.Exit(2)
    manifest = build_manifest(apt, root, profile, payslip_count=payslips)
    template = _find_template(root, apt.selbstauskunft_template)
    output = package_dir(apartment) / apt.output_filename

    result = validate_all(profile, apt, manifest, mapping, template, output)
    try:
        pet = _pet_form(apt, root)
    except ConfigError as e:
        _echo_err(f"Config error: {e}")
        raise typer.Exit(2)
    if pet:
        from .validation import validate_selbstauskunft

        result.extend(
            validate_selbstauskunft(profile, apt, pet[0], pet[1], label="Haustierantrag")
        )
    for w in result.warnings:
        typer.secho(f"WARN  {w}", fg=typer.colors.YELLOW)
    if not result.ok:
        for e in result.errors:
            typer.secho(f"ERROR {e}", fg=typer.colors.RED)
        _echo_err("Refusing to generate: fix the errors above.")
        raise typer.Exit(1)

    work = output.parent / "_generated"
    work.mkdir(parents=True, exist_ok=True)

    # 1. Begleitschreiben
    from .begleitschreiben import render as render_letter

    letter_pdf = work / "begleitschreiben.pdf"
    letter = render_letter(profile, apt, letter_pdf, TEMPLATES_DIR)
    for o in letter.omitted:
        typer.secho(f"WARN  begleitschreiben: omitted {o}", fg=typer.colors.YELLOW)

    # 2. Selbstauskunft
    selbst_pdf = work / "selbstauskunft.pdf"
    if template:
        fill = fill_selbstauskunft(
            template, mapping, {"profile": profile, "apartment": apt}, selbst_pdf
        )
        for label, _ in fill.review_items:
            typer.secho(f"REVIEW {label}", fg=typer.colors.CYAN)
    else:
        _echo_err("Selbstauskunft template not found under data root.")
        raise typer.Exit(1)

    # 2a. Pet-permission request (same deterministic filler as the form above)
    pet_pdf = work / "haustierantrag.pdf"
    if pet:
        pet_fill = fill_selbstauskunft(
            pet[1], pet[0], {"profile": profile, "apartment": apt}, pet_pdf
        )
        for label, _ in pet_fill.review_items:
            typer.secho(f"REVIEW Haustierantrag: {label}", fg=typer.colors.CYAN)

    # 2b. Redact IBANs in the on-disk source documents (payslips, rent proofs,
    # bank statements). Writes redacted copies into the work dir; originals are
    # untouched. The generated docs have no IBAN fields, so they are exempt.
    redacted_dir = work / "_redacted"
    redact_map: dict[Path, Path] = {}
    if not no_redact:
        from .redact import redact_ibans

        redacted_dir.mkdir(parents=True, exist_ok=True)
        total_ibans = 0
        seen_names: set[str] = set()
        for cat, item in manifest.items.items():
            if cat in ("begleitschreiben", "selbstauskunft", "haustierantrag"):
                continue
            for p in item.paths:
                if p.suffix.lower() != ".pdf":
                    continue  # images carry no extractable IBAN text
                # Unique, IBAN-free output name (source names may contain one).
                stem = _safe_stem(p.stem, seen_names)
                dst = redacted_dir / f"{stem}.pdf"
                try:
                    n = redact_ibans(p, dst)
                except Exception as e:  # don't silently ship an unredacted file
                    _echo_err(f"redaction failed for {p.name}: {e}")
                    raise typer.Exit(1)
                redact_map[p] = dst
                total_ibans += n
        if total_ibans:
            typer.secho(
                f"✓ redacted {total_ibans} IBAN(s) across source documents",
                fg=typer.colors.CYAN,
            )

    # 3. Assemble sections in order, injecting generated docs.
    sections: list[AssemblySection] = []
    for cat in manifest.order:
        if cat == "begleitschreiben":
            sections.append(AssemblySection(cat, [letter_pdf]))
        elif cat == "selbstauskunft":
            sections.append(AssemblySection(cat, [selbst_pdf]))
        elif cat == "haustierantrag":
            sections.append(AssemblySection(cat, [pet_pdf]))
        else:
            item = manifest.items[cat]
            if item.paths:
                paths = [redact_map.get(p, p) for p in item.paths]
                sections.append(AssemblySection(cat, paths))

    try:
        report = assemble(sections, output, overwrite=overwrite)
    except OutputExistsError as e:
        _echo_err(str(e))
        raise typer.Exit(1)

    typer.secho("✓ package created", fg=typer.colors.GREEN)
    typer.echo(f"  output: {report.output}")
    typer.echo(f"  pages:  {report.total_pages} (reopened OK: {report.reopened_ok})")
    for cat in manifest.order:
        if cat in report.section_pages:
            typer.echo(f"    {cat:22} {report.section_pages[cat]:>3} page(s)")
    raise typer.Exit(0)


@app.command("list-documents")
def list_documents(
    apartment: Path = typer.Argument(..., help="Path to apartment YAML config."),
    data_root: Path | None = typer.Option(None, help="Override the data root."),
    payslips: int = typer.Option(3, help="Payslip periods required per tenant."),
):
    """Show which documents are available, missing, or ambiguous (no contents)."""
    try:
        root, apt, profile = _load_inputs(apartment, data_root)
    except ConfigError as e:
        _echo_err(f"Config error: {e}")
        raise typer.Exit(2)

    manifest = build_manifest(apt, root, profile, payslip_count=payslips)
    for cat in manifest.order:
        item = manifest.items[cat]
        if cat in ("begleitschreiben", "selbstauskunft", "haustierantrag"):
            typer.secho(f"  {cat:22} (generated)", fg=typer.colors.BLUE)
            continue
        if item.errors:
            typer.secho(f"  {cat:22} ✗ {'; '.join(item.errors)}", fg=typer.colors.RED)
        else:
            names = ", ".join(p.name for p in item.paths) or "(none)"
            typer.secho(f"  {cat:22} ✓ {names}", fg=typer.colors.GREEN)
        for w in item.warnings:
            typer.secho(f"  {'':22}   ! {w}", fg=typer.colors.YELLOW)
    raise typer.Exit(0)


@app.command("inspect-template")
def inspect_template_cmd(
    template: Path = typer.Argument(
        None, help="PDF to inspect (default: docs/forms/selbstauskunft.pdf)."
    ),
    mapping: Path | None = typer.Option(DEFAULT_MAPPING, help="Mapping to diff against."),
):
    """Produce a draft field inventory for human review."""
    if template is None:
        try:
            template = forms_dir(resolve_data_root(None)) / DEFAULT_SELBSTAUSKUNFT_PDF
        except ConfigError as e:
            _echo_err(str(e))
            raise typer.Exit(2) from e
    if not template.is_file():
        _echo_err(f"not found: {template}")
        raise typer.Exit(2)
    m = Mapping.load(mapping) if mapping and Path(mapping).is_file() else None
    insp = inspect_template(template, m)
    typer.echo(f"pages: {insp.pages}")
    typer.echo(f"fields: {len(insp.field_names)}")
    for n in insp.field_names:
        typer.echo(f"  - {n}")
    if m:
        if insp.mapped_not_in_template:
            typer.secho(
                f"\nMapped but NOT in template ({len(insp.mapped_not_in_template)}):",
                fg=typer.colors.RED,
            )
            for n in insp.mapped_not_in_template:
                typer.echo(f"  - {n}")
        if insp.template_not_in_mapping:
            typer.secho(
                f"\nIn template but NOT mapped ({len(insp.template_not_in_mapping)}):",
                fg=typer.colors.YELLOW,
            )
            for n in insp.template_not_in_mapping:
                typer.echo(f"  - {n}")
        if not insp.has_drift:
            typer.secho("\n✓ mapping matches template", fg=typer.colors.GREEN)
    raise typer.Exit(0)


if __name__ == "__main__":
    app()
