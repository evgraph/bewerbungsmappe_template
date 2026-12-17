"""Loading + validation of apartment configuration and the data root.

The data root (the folder holding docs/ and applications/ — layout in
paths.py) is resolved from, in order of precedence:
  1. an explicit path passed on the CLI,
  2. the BEWERBUNGSMAPPE_DATA_ROOT environment variable,
  3. a `data_root:` key in ~/.config/bewerbungsmappe/settings.yaml,
  4. the repo itself (the default: <repo>/docs, <repo>/applications).

Nothing is uploaded anywhere.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from .paths import DEFAULT_DATA_ROOT, docs_dir

ENV_DATA_ROOT = "BEWERBUNGSMAPPE_DATA_ROOT"
SETTINGS_PATH = Path.home() / ".config" / "bewerbungsmappe" / "settings.yaml"


class ConfigError(Exception):
    """Raised when configuration is missing or invalid (no sensitive values)."""


def resolve_data_root(explicit: str | os.PathLike[str] | None = None) -> Path:
    """Resolve the personal-document data root without inventing a path."""
    if explicit:
        root = Path(explicit).expanduser()
    elif os.environ.get(ENV_DATA_ROOT):
        root = Path(os.environ[ENV_DATA_ROOT]).expanduser()
    elif SETTINGS_PATH.is_file():
        data = yaml.safe_load(SETTINGS_PATH.read_text()) or {}
        if not data.get("data_root"):
            raise ConfigError(
                f"{SETTINGS_PATH} exists but has no 'data_root'. "
                f"Set {ENV_DATA_ROOT} or add 'data_root:' to that file."
            )
        root = Path(str(data["data_root"])).expanduser()
    elif docs_dir(DEFAULT_DATA_ROOT).is_dir():
        root = DEFAULT_DATA_ROOT
    else:
        raise ConfigError(
            f"No docs/ folder found. Run `bewerbungsmappe init` to create {docs_dir(DEFAULT_DATA_ROOT)}, "
            f"or point {ENV_DATA_ROOT} / --data-root at your own folder."
        )
    if not root.exists():
        raise ConfigError(f"Configured data root does not exist: {root}")
    if not root.is_dir():
        raise ConfigError(f"Configured data root is not a directory: {root}")
    return root


# --------------------------------------------------------------------------
# Apartment configuration schema
# --------------------------------------------------------------------------


class DocumentToggles(BaseModel):
    """Which document categories to include. Mandatory categories cannot be
    switched off here; they are enforced by validation regardless."""

    begleitschreiben: bool = True
    # Applicant photo(s) — JPG/PNG/PDF from docs/photo/, placed right after the
    # cover letter. Opt-in.
    photo: bool = False
    selbstauskunft: bool = True
    schufa: bool = True
    mietschuldenfreiheit: bool = True
    payslips_tenant1: bool = True
    payslips_tenant2: bool = True
    id_copies: bool = True
    # Optional extra categories (off by default) — see project decisions.
    account_statements: bool = False
    employment_contract: bool = False
    # Per-tenant document categories — opt-in, used to group a package by person
    # (tenant 1's docs, then tenant 2's). Enable these (and set the apartment
    # `order`) instead of the combined schufa/id_copies/employment_contract.
    schufa_tenant1: bool = False
    schufa_tenant2: bool = False
    id_copies_tenant1: bool = False
    id_copies_tenant2: bool = False
    anmeldung_tenant1: bool = False
    anmeldung_tenant2: bool = False
    employment_contract_tenant1: bool = False
    employment_contract_tenant2: bool = False
    # Pet-keeping permission request (landlord form, generated + filled) and
    # its supporting documents (photo, Tierhalterhaftpflicht proof) from
    # documents/haustier/. Opt-in per application.
    haustierantrag: bool = False
    haustier_nachweise: bool = False


class ApartmentConfig(BaseModel):
    """One apartment application. Contains apartment-specific facts only;
    personal facts live solely in the profile."""

    application_id: str = Field(min_length=1)
    object_address_line1: str | None = None
    object_address_line2: str | None = None
    landlord_name: str | None = None
    listing_url: str | None = None

    # Which Selbstauskunft template/mapping to use for this application. Matches
    # a docs/forms/<id>.mapping.yaml (+ <id>.pdf) pair. Defaults to
    # the generic ImmoScout24 form; set e.g. "acme_v1" for a landlord-
    # specific form. The named template PDF is looked up before the generic one.
    selbstauskunft_template: str | None = None
    # Landlord pet-permission form, e.g. "acme_haustier_v1" — a
    # docs/forms/<id>.pdf + <id>.mapping.yaml pair. Used when the
    # `haustierantrag` document toggle is on.
    haustierantrag_template: str | None = None
    verwaltungseinheit: str | None = None     # landlord's unit/property code, if stated

    # Mietobjekt financials (strings/ints kept simple; formatters handle display)
    mietbeginn: date | None = None
    einzugstermin: date | None = None
    nettokaltmiete_eur: float | None = None
    betriebskosten_eur: float | None = None
    kaution_eur: float | None = None
    # Further listing facts some landlord forms ask for (e.g. MUREK). Taken
    # from the exposé only; leave unset when the listing does not state them.
    heizkosten_eur: float | None = None
    gesamtmiete_eur: float | None = None
    immobilientyp: str | None = None          # wohnung | einfamilienhaus | …
    geschoss_lage: str | None = None
    flaeche_qm: float | None = None
    zimmer: float | None = None
    ausstattung: str | None = None
    aufmerksam_durch: str | None = None       # anzeige | werbung | empfehlung | initiativ
    besichtigt: bool | None = None
    besichtigung_details: str | None = None   # Datum, Uhrzeit, Kontaktperson

    ort: str | None = None
    datum: date | None = None

    # Free-form apartment facts usable by the Begleitschreiben template.
    # Only explicit values here may be stated in the letter — never invented.
    highlights: list[str] = Field(default_factory=list)
    reason_fit: str | None = None
    notes: str | None = None

    output_filename: str = "Bewerbungsmappe.pdf"
    documents: DocumentToggles = Field(default_factory=DocumentToggles)
    # Override the default document order if needed (list of category keys)…
    order: list[str] | None = None
    # …or pick a named order from documents.ORDER_PRESETS instead of listing it.
    order_preset: Literal["default", "per_tenant_blocks"] | None = None

    @model_validator(mode="after")
    def _one_order_source(self) -> ApartmentConfig:
        if self.order is not None and self.order_preset is not None:
            raise ValueError("set either `order` or `order_preset`, not both")
        return self

    @field_validator("application_id")
    @classmethod
    def _safe_id(cls, v: str) -> str:
        if any(c in v for c in '/\\:*?"<>|'):
            raise ValueError("application_id must be filesystem-safe")
        return v


def load_apartment(path: str | os.PathLike[str]) -> ApartmentConfig:
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"Apartment config not found: {p}")
    raw: dict[str, Any] = yaml.safe_load(p.read_text()) or {}
    try:
        return ApartmentConfig.model_validate(raw)
    except Exception as e:  # pydantic ValidationError -> actionable, no values
        raise ConfigError(f"Invalid apartment config {p.name}: {_short(e)}") from e


def _short(exc: Exception) -> str:
    """Condense a pydantic error to field names without echoing values."""
    from pydantic import ValidationError

    if isinstance(exc, ValidationError):
        parts = []
        for err in exc.errors():
            loc = ".".join(str(x) for x in err["loc"])
            parts.append(f"{loc}: {err['msg']}")
        return "; ".join(parts)
    return str(exc)
