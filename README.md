# Bewerbungsmappe Generator

A local, offline CLI that assembles a complete German apartment rental
application (*Bewerbungsmappe*) for two tenants into **one ordered PDF**.

It generates a personalized *Begleitschreiben*, deterministically fills the
*Mieterselbstauskunft* from a reviewed field mapping, discovers the required
source documents (SCHUFA, payslips, tenancy certificate, ID copies, …),
validates everything, and merges it all in a configurable order.

**Nothing leaves your machine.** No cloud, no external APIs, no telemetry. Your
personal documents stay on your NAS / local disk and are never committed to git
or uploaded anywhere.

---

## How it works

```
profile.yaml  ─┐
apartment.yaml ─┼─►  validate  ─►  errors / warnings (nothing generated)
source docs   ─┘         │
                         └──►  create  ─►  Begleitschreiben (generated)
                                          Selbstauskunft (re-filled)
                                          + SCHUFA, payslips, …   ─►  Bewerbungsmappe.pdf
```

- **One source of truth.** Every personal fact lives once, in `profile.yaml`.
  Apartment-specific facts live in each `apartment.yaml`. Nothing is duplicated.
- **Deterministic Selbstauskunft.** The form is filled from
  `templates/selbstauskunft/immoscout24_v1.mapping.yaml`, a reviewed, explicit
  field-by-field mapping. Unknown values are left **blank** — never silently set
  to "Nein", 0, or "".
- **Nothing is invented.** The letter states only verified profile data and the
  apartment facts you write in the config.

---

## Installation

Requires Python 3.11+ on macOS.

```bash
cd bewerbungsmappe
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
```

`WeasyPrint` (nicer letter typography) is **optional** — if it or its system
libraries (pango/cairo) are missing, the Begleitschreiben falls back to a
plainer built-in renderer. To enable it:

```bash
.venv/bin/python -m pip install -e ".[pdf]"
# and the system libs, e.g.:  brew install pango
```

---

## The default Selbstauskunft (ImmoScout24)

The repo ships the field mapping for ImmoScout24's free *Mieterselbstauskunft*
(`templates/selbstauskunft/immoscout24_v1.mapping.yaml`), not the PDF itself.
Download the form from ImmoScout24's
[Mieterselbstauskunft page](https://www.immobilienscout24.de/wissen/mieten/mieterselbstauskunft.html)
("Vorlage Mieterselbstauskunft") and save it as
`<data_root>/templates/selbstauskunft.pdf`. Then check it matches the mapping:

```bash
bewerbungsmappe inspect-template <data_root>/templates/selbstauskunft.pdf
```

`✓ mapping matches template` → ready. If ImmoScout has changed the form (drift
reported), onboard the new version like any landlord form
(`scripts/fill_external_form.py fields …`, skill *add-landlord-form*).

## Configure the data root

The folder holding your personal documents (e.g. the NAS mount) is **not**
hard-coded. Set it once:

```bash
export BEWERBUNGSMAPPE_DATA_ROOT="/Volumes/NAS/ApartmentApplications"
```

…or create `~/.config/bewerbungsmappe/settings.yaml`:

```yaml
data_root: /Volumes/NAS/ApartmentApplications
```

You can also override per-run with `--data-root <path>`.

### Expected data-root layout

```
<data_root>/
  profile/
    profile.yaml                 # the authoritative profile (NEVER committed)
    passports/         *_ID.pdf, *_ID.jpg, passport_*.pdf  (.jpg auto-converted)
    schufa/            SCHUFA_*.pdf
    payslips/
      erika/       Payslip_YYYY-MM-DD.pdf   (or one multi-month file)
      max/          Payslip_YYYY-MM-DD.pdf
    mietschuldenfreiheit/  *mietschuldenfrei*.pdf
  templates/
    selbstauskunft.pdf           # the blank Selbstauskunft form
  applications/
    2026-10-28_musterallee-10/       apartment.yaml   (<id> = date_slug)
    ...
  output/
    <application-id>/  Bewerbungsmappe.pdf      (generated here)
```

Each tenant's payslip folder name is set by `payslip_dir:` in their profile
entry (e.g. `erika` / `max`), and the number of recent monthly payslips
required for that tenant by `payslip_count:` — so a tenant who recently started
a job can require fewer (e.g. 1) without weakening the rule for the other.

Copy `config/profile.example.yaml` → `<data_root>/profile/profile.yaml` and
`config/apartment.example.yaml` → `<data_root>/applications/<id>/apartment.yaml`,
then fill in your real values. The examples contain **synthetic data only**.

---

## Usage

```bash
# 1. Check everything before generating (no output produced)
bewerbungsmappe validate <data_root>/applications/<id>/apartment.yaml

# 2. See which documents were found / are missing / are ambiguous
bewerbungsmappe list-documents <data_root>/applications/<id>/apartment.yaml

# 3. Generate the package (only if validation passes)
bewerbungsmappe create <data_root>/applications/<id>/apartment.yaml

# Re-generate over an existing package (explicit opt-in)
bewerbungsmappe create .../apartment.yaml --overwrite

# Inspect a Selbstauskunft template and diff it against the mapping
bewerbungsmappe inspect-template <path-to-form.pdf>
```

**Exit codes:** `0` success · `1` validation/assembly error · `2` config/usage
error. Suitable for scripting.

### Default document order

1. Begleitschreiben → 2. Selbstauskunft → 3. SCHUFA →
4. Mietschuldenfreiheitsbescheinigung → 5. Payslips (tenant 1) →
6. Payslips (tenant 2) → 7. ID copies → *(optional)* account statements →
*(optional)* employment contract.

Override per application with an `order:` list — or a named
`order_preset:` (`per_tenant_blocks`: forms, Mietschuldenfreiheit, then all of
tenant 1's documents, then all of tenant 2's, then pet proofs) — and
`documents:` toggles in `apartment.yaml`. Mandatory categories are never
silently omitted, and a category that is switched on but missing from the
order is reported as a warning.

---

## Payslip selection

For each tenant the resolver selects the **3 most recent distinct monthly
periods**, keyed on an explicit `YYYY-MM(-DD)` in the filename (not file
timestamps). It reports:
- duplicate periods (two files for the same month) → **error, stops**;
- fewer than 3 distinct months → **error**;
- a single multi-month file with no period in the name → **accepted with a
  warning** to confirm it covers the right months.

Ambiguity is never resolved silently.

---

## Privacy & safety

- All processing is local; no network calls, no telemetry, no uploads.
- `.gitignore` excludes all personal documents, real configs, and generated
  packages. Only synthetic data ships in the repo.
- Source files are opened **read-only** and never modified.
- Output is written to a temp file and moved into place only after it re-opens
  and verifies; an existing package is never overwritten without `--overwrite`.
- Error messages name the missing field/document without printing its value.
- Files under an `originals DO NOT SEND`-style folder are never selected.
- `profile/` holds the **redacted** copies used by default (passport/ID numbers, CAN, residence-permit serial, Steuer-ID, SV-Nr. and IBANs removed). Unredacted originals live in `profile/_originals/` (same sub-paths); any folder whose name contains "original" is never selected. Build the redacted copies with `scripts/redact_profile.py` (see below).

**Your responsibility:** NAS access controls, encryption, and backups. A local
tool does not secure the NAS itself. See `docs/architecture.md`.

---

## Helper scripts

| Script | Purpose |
|---|---|
| `scripts/measure_form.py <form.pdf> [--png DIR]` | Coordinates of labels, underlines, ☐ boxes and table cells in a flat form (+ grid PNGs). |
| `scripts/build_form_template.py forms/<id>.fields.yaml <form.pdf> [--preview DIR] [--check-mapping]` | Stamp widgets onto a flat landlord form from its field spec → `templates/selbstauskunft/<id>.pdf`. |
| `scripts/fill_external_form.py fields\|fill …` | Landlord's own *fillable* form: list fields + skeleton mapping, then fill from the profile. |
| `scripts/redact_profile.py <_originals> <profile>` | Redacted copies of the profile documents, driven by `redaction.yaml` (see `config/redaction.example.yaml`), always re-verified. |
| `scripts/check_package.py <package.pdf> [--profile …] [--png DIR]` | Final check before sending: readable IBAN / Steuer-ID / SV-Nr., duplicate pages, size, contact sheets. |

Landlord forms are added **on demand** (skill *add-landlord-form*): a field spec
in `forms/<id>.fields.yaml` plus a mapping in `templates/selbstauskunft/`. The
built template PDF is a copy of the landlord's form, so it stays local
(gitignored) and is rebuilt from the spec + the landlord's original.

## Claude skills

`.claude/skills/` holds step-by-step workflows for Claude (Claude Code /
Cowork pick them up automatically in this repo):

- **new-flat-application** — listing → `apartment.yaml` → validate → create →
  review → `check_package` → log.
- **add-landlord-form** — support a new landlord form (flat or fillable).
- **redact-documents** — refresh and verify the redacted profile documents.

## Development

```bash
.venv/bin/python -m pytest        # synthetic fixtures only
.venv/bin/ruff check src tests
```

No real passports, SCHUFA, or payslips are ever used as fixtures. The tests
build a synthetic data root (including a synthetic fillable form) on a tmp path.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `No data root configured` | Set `BEWERBUNGSMAPPE_DATA_ROOT` or `--data-root`. |
| `Selbstauskunft template not found` | Put the blank form at `<data_root>/templates/selbstauskunft.pdf` or anywhere matching `*selbstauskunft*.pdf`. |
| `Selbstauskunft template changed …` | The form's fields differ from the mapping. Run `inspect-template` and review `immoscout24_v1.mapping.yaml` before trusting output. |
| `only N distinct monthly payslip period(s)` | Name payslips `Payslip_YYYY-MM-DD.pdf`, one per month. |
| `Output already exists` | Re-run with `--overwrite`. |
| Letter looks plain | WeasyPrint not installed; see Installation. |

See `docs/` for architecture and the full Selbstauskunft field specification.
