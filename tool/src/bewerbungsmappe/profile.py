"""The single authoritative tenant/household profile.

One source of truth for every personal fact. No personal fact is duplicated in
apartment configs. Fields are deliberately permissive (most Optional) because
the Selbstauskunft mapping decides which are *required*; a missing value is
represented as `None` (absent), never silently coerced to an empty string.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from .config import ConfigError, _short


class Declarations(BaseModel):
    """Per-tenant yes/no legal declarations on the Nudelmann Selbstauskunft
    (pages 2–3). Each is a tri-state: True = "ja", False = "nein", None =
    UNANSWERED (both boxes left blank). A false declaration can void the lease,
    so none of these is ever inferred — only an explicit True/False is marked.
    """

    mietrueckstaende: bool | None = None            # Mietrückstände aus Mietverhältnissen?
    raeumungsklage: bool | None = None              # Räumungsklage in letzten 5 Jahren?
    zwangsvollstreckung: bool | None = None         # Zwangsvollstreckung (Miete) in 5 J.?
    eidesstattliche_versicherung: bool | None = None  # eidesstattliche Versicherung in 5 J.?
    insolvenz: bool | None = None                   # Insolvenzverfahren in 5 Jahren?
    vorstrafen: bool | None = None                  # Vorstrafen/Haftbefehl (Miete)?
    sozialleistungen: bool | None = None            # Sozialleistungen für Miete/Kaution?
    gewerbliche_nutzung: bool | None = None         # gewerbliche Nutzung beabsichtigt?
    weitere_personen_aufnahme: bool | None = None   # weitere Personen aufnehmen / WG?
    musikinstrumente: bool | None = None            # Musikinstrumente?
    # MUREK Mietantrag (page 2). Broader questions than the Nudelmann ones
    # above, so they are separate keys — never derived from them.
    sozialleistungen_bezug: bool | None = None      # Beziehen Sie Sozialleistungen (allg.)?
    fristlose_kuendigung: bool | None = None        # jemals außerordentlich fristlos gekündigt?
    vollstreckung_5j: bool | None = None            # Vollstreckungsmaßnahmen (allg.) in 5 J.?


class Tenant(BaseModel):
    # Identity
    name_vorname: str                       # "Nachname Vorname" as printed
    geburtsdatum: date | None = None
    geburtsort: str | None = None
    staatsangehoerigkeit: str | None = None
    ausweisnummer: str | None = None          # Personalausweis-/Reisepassnummer
    familienstand: str | None = None
    anschrift: str | None = None
    telefon: str | None = None
    telefon_mobil: str | None = None
    email: str | None = None
    # Previous landlord (legal: may be left blank)
    vorvermieter_zeile1: str | None = None
    vorvermieter_zeile2: str | None = None
    # Employment
    arbeitgeber: str | None = None
    arbeitgeber_anschrift: str | None = None
    arbeitgeber_kontakt: str | None = None    # Telefon oder E-Mail (HR)
    beschaeftigt_seit: date | None = None
    beruf: str | None = None
    selbststaendig_als: str | None = None
    nettoeinkommen_eur: float | None = None
    # Signature line (typed name)
    unterschrift_name: str | None = None
    # Payslip discovery: subfolder under documents/payslips/ (e.g. "erika")
    # and how many recent monthly periods are required for THIS tenant. A newly
    # started job may legitimately have fewer than the default; set it here.
    payslip_dir: str | None = None
    payslip_count: int | None = None
    # Filename slug that identifies THIS tenant's person-specific documents
    # (SCHUFA, ID, Anmeldung, work contract) inside their shared folders, e.g.
    # "erika" matches "SCHUFA_Erika.pdf". Falls back to payslip_dir,
    # then the tenant key, when unset.
    doc_slug: str | None = None
    # Yes/no legal declarations (Nudelmann form). Default: all unanswered.
    declarations: Declarations = Field(default_factory=Declarations)


class HouseholdMember(BaseModel):
    name: str | None = None
    vornamen: str | None = None
    verwandtschaftsgrad: str | None = None
    geburtsdatum: date | None = None
    einkommen_eur: float | None = None


class Hund(BaseModel):
    """Dog details for a pet-permission request. Nothing is inferred from the
    free-text `household.haustiere`; fill these explicitly."""

    anzahl: int | None = None
    name: str | None = None
    alter: str | None = None          # as you want it printed, e.g. "3 Jahre"
    geschlecht: str | None = None     # e.g. "Rüde" / "Hündin"
    rasse: str | None = None
    gewicht: str | None = None        # informational; not on every form


class Household(BaseModel):
    einziehende_personen: int | None = None
    haustiere: str | None = None
    hund: Hund | None = None
    mietverhaeltnis_seit: date | None = None
    kuendigung_grund: str | None = None
    # Current landlord (shared — both tenants cohabit). Two lines: name, then
    # address/phone. Feeds the Nudelmann form's "derzeitiger Vermieter" field.
    aktueller_vermieter_zeile1: str | None = None
    aktueller_vermieter_zeile2: str | None = None
    aktueller_vermieter_kontakt: str | None = None   # Telefon oder E-Mail


class Obligations(BaseModel):
    teilzahlungen_eur: float | None = None
    teilzahlungen_bis: date | None = None
    darlehen_eur: float | None = None
    darlehen_bis: date | None = None
    sonstige_einmal_eur: float | None = None
    sonstige_einmal_bis: date | None = None
    sonstige_eur: float | None = None


class Profile(BaseModel):
    tenants: dict[str, Tenant]              # keys: t1, t2
    household: Household = Field(default_factory=Household)
    household_members: list[HouseholdMember] = Field(default_factory=list)
    obligations: Obligations = Field(default_factory=Obligations)

    def tenant(self, key: str) -> Tenant:
        if key not in self.tenants:
            raise ConfigError(f"Profile has no tenant '{key}'")
        return self.tenants[key]


def load_profile(path: str | os.PathLike[str]) -> Profile:
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"Profile not found: {p}")
    raw: dict[str, Any] = yaml.safe_load(p.read_text()) or {}
    try:
        return Profile.model_validate(raw)
    except Exception as e:
        raise ConfigError(f"Invalid profile {p.name}: {_short(e)}") from e
