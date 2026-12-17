"""Builds the ordered document manifest for an application.

Maps each enabled category to resolved source files via the DocumentResolver,
using the default filename conventions for the NAS layout. The generated
Begleitschreiben and Selbstauskunft are injected by the caller (cli.create)
after rendering; discovery here covers the on-disk source categories.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .config import ApartmentConfig
from .documents import DEFAULT_ORDER, MANDATORY, ORDER_PRESETS, DocumentResolver, ResolvedItem
from .paths import documents_dir
from .profile import Profile

# Categories produced by the tool itself; resolved/validated elsewhere, so the
# on-disk "no files" check does not apply to them.
GENERATED = {"begleitschreiben", "selbstauskunft", "haustierantrag"}

# Default filename conventions (case-insensitive). All discovery happens under
# <data_root>/documents/ (see paths.py) — never in applications/ or forms/,
# and never in documents/_originals/ (unredacted):
#   schufa/, mietschuldenfreiheit/, passports/, payslips/<tenant>/, …
# Adjust here (or via future config) without touching code elsewhere.
CONVENTIONS = {
    "schufa": ["SCHUFA*.pdf", "*schufa*.pdf"],
    "mietschuldenfreiheit": [
        "*mietschuldenfrei*.pdf",
        "*Mietschuldenfreiheit*.pdf",
        "*Umsatzdetails*.pdf",  # rent-payment proofs backing the Bescheinigung
    ],
    "id_copies": ["*_ID.*", "*ID.jpg", "*ID.pdf", "*Ausweis*.*", "*passport*.*", "*passport*.pdf"],
    "account_statements": ["*Account_statement*.pdf", "*Kontoauszug*.pdf"],
    "employment_contract": [
        "*Employment_Contract*.pdf",
        "*Work_contract*.pdf",
        "*job_contract*.pdf",
        "*Arbeitsvertrag*.pdf",
    ],
}

# Which profile subfolder each category is discovered under. Categories not
# listed are searched across the whole data root (minus do-not-send folders).
CATEGORY_SUBDIR = {
    "schufa": "schufa",
    "mietschuldenfreiheit": "mietschuldenfreiheit",
    "id_copies": "passports",
    "employment_contract": "work_contract",
}

# Maps the two payslip categories to the profile tenant key whose payslip_dir /
# payslip_count drive discovery under documents/payslips/<dir>/.
PAYSLIP_TENANT_KEY = {
    "payslips_tenant1": "t1",
    "payslips_tenant2": "t2",
}

# Per-tenant document categories: same filename conventions as a "base"
# category, but discovery is filtered to the tenant whose `doc_slug` appears in
# the filename. Maps category -> (base_key_for_patterns_and_subdir, tenant_key).
# `anmeldung` is its own base (new folder + patterns, below).
PER_TENANT_CATEGORY = {
    "schufa_tenant1": ("schufa", "t1"),
    "schufa_tenant2": ("schufa", "t2"),
    "id_copies_tenant1": ("id_copies", "t1"),
    "id_copies_tenant2": ("id_copies", "t2"),
    "employment_contract_tenant1": ("employment_contract", "t1"),
    "employment_contract_tenant2": ("employment_contract", "t2"),
    "anmeldung_tenant1": ("anmeldung", "t1"),
    "anmeldung_tenant2": ("anmeldung", "t2"),
}

# Patterns/subdir for base categories used only by per-tenant variants.
EXTRA_CONVENTIONS = {
    "anmeldung": ["*Meldebescheinigung*.pdf", "*Anmeldung*.pdf", "*Meldebestätigung*.pdf"],
}
# Pet photo + Tierhalterhaftpflicht proof for a pet-permission request.
HAUSTIER_SUBDIR = "haustier"

# Categories that take every file of one docs/ folder, images included:
# category -> (folder, what it should contain — for the error message)
FOLDER_CATEGORIES = {
    "photo": ("photo", "applicant photo, JPG/PNG/PDF"),
    "haustier_nachweise": (HAUSTIER_SUBDIR, "pet photo, Haftpflicht proof"),
}

EXTRA_SUBDIR = {
    "anmeldung": "anmeldung",
}


def _tenant_slug(profile: Profile | None, tenant_key: str) -> str:
    """The filename slug identifying a tenant's personal documents."""
    t = profile.tenants.get(tenant_key) if profile else None
    if t and t.doc_slug:
        return t.doc_slug
    if t and t.payslip_dir:
        return t.payslip_dir
    return tenant_key


@dataclass
class Manifest:
    order: list[str]
    items: dict[str, ResolvedItem] = field(default_factory=dict)
    # Switched on under `documents:` but absent from the effective order, so
    # they would be silently left out of the package — surfaced as warnings.
    unordered: list[str] = field(default_factory=list)

    def ordered_items(self) -> list[ResolvedItem]:
        return [self.items[c] for c in self.order if c in self.items]

    @property
    def errors(self) -> list[str]:
        out: list[str] = []
        for cat, item in self.items.items():
            for e in item.errors:
                out.append(f"[{cat}] {e}")
            if (
                cat in MANDATORY
                and cat not in GENERATED
                and not item.paths
                and not item.errors
            ):
                out.append(f"[{cat}] mandatory category has no files")
        return out

    @property
    def warnings(self) -> list[str]:
        out = [f"[{cat}] {w}" for cat, item in self.items.items() for w in item.warnings]
        out += [
            f"[{cat}] switched on under documents: but not in the document order — left out"
            for cat in self.unordered
        ]
        return out


def _enabled(apt: ApartmentConfig) -> list[str]:
    return [c for c, on in apt.documents.model_dump().items() if on]


def _base_order(apt: ApartmentConfig) -> list[str]:
    if apt.order:
        return apt.order
    if apt.order_preset:
        return ORDER_PRESETS[apt.order_preset]
    return DEFAULT_ORDER


def _effective_order(apt: ApartmentConfig) -> list[str]:
    enabled = set(_enabled(apt))
    return [c for c in _base_order(apt) if c in enabled]


def unordered_categories(apt: ApartmentConfig) -> list[str]:
    """Enabled categories that the effective order would drop."""
    order = set(_base_order(apt))
    return [c for c in _enabled(apt) if c not in order]


def build_manifest(
    apt: ApartmentConfig,
    data_root: Path,
    profile: Profile | None = None,
    *,
    payslip_count: int = 3,
) -> Manifest:
    """Resolve on-disk source categories (not the generated docs).

    Payslips are discovered under ``documents/payslips/<tenant.payslip_dir>/``.
    The required period count per tenant is ``tenant.payslip_count`` when set,
    otherwise the ``payslip_count`` default (used so a newly started job can
    require fewer payslips without changing the global rule).
    """
    resolver = DocumentResolver(data_root=documents_dir(data_root))
    order = _effective_order(apt)
    manifest = Manifest(order=order, unordered=unordered_categories(apt))

    for cat in order:
        if cat in GENERATED:
            # Generated later; placeholder so order is preserved.
            manifest.items[cat] = ResolvedItem(category=cat)
            continue
        if cat in FOLDER_CATEGORIES:
            # Every file in one folder (images allowed). Scoped strictly to that
            # folder — never a whole-root search.
            folder, what = FOLDER_CATEGORIES[cat]
            if not (documents_dir(data_root) / folder).is_dir():
                manifest.items[cat] = ResolvedItem(
                    category=cat, errors=[f"folder docs/{folder}/ not found ({what})"]
                )
            else:
                manifest.items[cat] = resolver.resolve_glob(
                    cat, ["*"], allow_images=True, subdir=folder
                )
            continue
        if cat in PAYSLIP_TENANT_KEY:
            manifest.items[cat] = _resolve_payslips_for_tenant(
                resolver, cat, profile, default_count=payslip_count
            )
            continue
        if cat in PER_TENANT_CATEGORY:
            base_key, tenant_key = PER_TENANT_CATEGORY[cat]
            patterns = CONVENTIONS.get(base_key) or EXTRA_CONVENTIONS[base_key]
            subdir = CATEGORY_SUBDIR.get(base_key) or EXTRA_SUBDIR.get(base_key)
            manifest.items[cat] = resolver.resolve_glob(
                cat,
                patterns,
                allow_images=base_key == "id_copies",
                subdir=subdir,
                slug=_tenant_slug(profile, tenant_key),
            )
            continue
        if cat in CONVENTIONS:
            allow_images = cat == "id_copies"
            manifest.items[cat] = resolver.resolve_glob(
                cat,
                CONVENTIONS[cat],
                allow_images=allow_images,
                subdir=CATEGORY_SUBDIR.get(cat),
            )
            continue
        manifest.items[cat] = ResolvedItem(
            category=cat, errors=[f"no resolver configured for category '{cat}'"]
        )
    return manifest


def _resolve_payslips_for_tenant(
    resolver: DocumentResolver,
    category: str,
    profile: Profile | None,
    *,
    default_count: int,
) -> ResolvedItem:
    tenant_key = PAYSLIP_TENANT_KEY[category]
    tenant = profile.tenants.get(tenant_key) if profile else None
    # Default folder name = tenant_key; overridable via profile.
    folder = (tenant.payslip_dir if tenant and tenant.payslip_dir else tenant_key)
    count = tenant.payslip_count if tenant and tenant.payslip_count else default_count
    return resolver.resolve_payslips(f"payslips/{folder}", category, n=count)
