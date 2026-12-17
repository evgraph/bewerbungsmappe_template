"""Validation stage — runs before any PDF generation.

Separates errors (block generation) from warnings (review). Messages are
actionable and never print sensitive values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .config import ApartmentConfig
from .manifest import Manifest
from .profile import Profile
from .selbstauskunft import Mapping, TemplateInspection, inspect_template, resolve_values


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def extend(self, other: ValidationResult) -> None:
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)


def validate_selbstauskunft(
    profile: Profile,
    apt: ApartmentConfig,
    mapping: Mapping,
    template_pdf: Path | None,
    label: str = "Selbstauskunft",
) -> ValidationResult:
    res = ValidationResult()

    # Template drift check (only if we have the real template on disk).
    if template_pdf and template_pdf.is_file():
        insp: TemplateInspection = inspect_template(template_pdf, mapping)
        if insp.mapped_not_in_template:
            res.errors.append(
                f"{label} template changed — mapped fields missing from "
                f"template: {', '.join(insp.mapped_not_in_template[:5])}"
                + (" …" if len(insp.mapped_not_in_template) > 5 else "")
            )
        if insp.template_not_in_mapping:
            res.warnings.append(
                f"{label} template has unmapped fields: "
                f"{', '.join(insp.template_not_in_mapping[:5])}"
                + (" …" if len(insp.template_not_in_mapping) > 5 else "")
            )
        if not insp.count_matches:
            res.warnings.append(
                f"{label} field count ({len(insp.field_names)}) differs "
                f"from mapping's expected ({mapping.expected_field_count})."
            )

    fill = resolve_values(mapping, {"profile": profile, "apartment": apt})
    for spec in fill.missing_required:
        res.errors.append(f"{label}: required field '{spec.label}' is missing")
    return res


def validate_all(
    profile: Profile,
    apt: ApartmentConfig,
    manifest: Manifest,
    mapping: Mapping,
    template_pdf: Path | None,
    output_path: Path,
) -> ValidationResult:
    res = ValidationResult()

    # Document manifest (missing files, duplicates, ambiguity, unreadable).
    res.errors.extend(manifest.errors)
    res.warnings.extend(manifest.warnings)

    # Selbstauskunft mapping + required profile data.
    res.extend(validate_selbstauskunft(profile, apt, mapping, template_pdf))

    # Output directory accessibility.
    out_dir = output_path.parent
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        probe = out_dir / ".write_probe"
        probe.write_text("")
        probe.unlink()
    except Exception:
        res.errors.append(f"output directory is not writable: {out_dir}")

    if output_path.exists():
        res.warnings.append(
            f"output already exists: {output_path.name} "
            "(generation will require --overwrite)"
        )
    return res
