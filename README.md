# Bewerbungsmappe Generator

A local, offline tool that assembles a complete German apartment rental
application (*Bewerbungsmappe*) for one or two tenants into **one ordered PDF**:
Selbstauskunft, SCHUFA, payslips, ID copies, Mietschuldenfreiheit, … filled and
checked from your own data.

**Nothing leaves your machine.** No cloud, no external APIs, no telemetry.

---

## Two parts: yours and the tool's

```
bewerbungsmappe/
├── my/        ← YOURS. Profile, documents, forms, applications, output.
│              Gitignored — never committed. See my/README.md.
├── tool/      ← THE TOOL. Code, scripts, tests, built-in templates, examples.
│              Don't edit; `git pull` updates it.
├── .claude/skills/   workflows for Claude (new application, landlord form, redaction)
├── pyproject.toml
└── README.md
```

```
my/
├── profile.yaml                      every personal fact, once
├── documents/
│   ├── _originals/<category>/        unredacted originals (never sent)
│   ├── passports/ schufa/ payslips/<name>/ mietschuldenfreiheit/
│   │   anmeldung/ work_contract/ haustier/     redacted copies
│   └── redaction.yaml
├── forms/                            selbstauskunft.pdf (ImmoScout24) + landlord forms you add
├── applications/<date>_<street>/apartment.yaml
└── output/<application_id>/          generated PDFs
```

`my/` is the default data folder. To keep it elsewhere (e.g. an encrypted
disk), move it and set `BEWERBUNGSMAPPE_DATA_ROOT`, `data_root:` in
`~/.config/bewerbungsmappe/settings.yaml`, or pass `--data-root`.

---

## How it works

```
my/profile.yaml ──────────────┐
my/applications/…/apartment.yaml ─┼─►  validate  ─►  errors / warnings (nothing generated)
my/documents/…  ──────────────┘         │
                                        └──►  create  ─►  my/output/<id>/Bewerbungsmappe.pdf
```

- **One source of truth.** Every personal fact lives once, in `my/profile.yaml`.
  Apartment facts live in each `apartment.yaml`. Nothing is duplicated.
- **Deterministic forms.** Each Selbstauskunft is filled from a reviewed,
  field-by-field mapping. Unknown values stay **blank** — never "Nein", 0 or "".
- **Nothing is invented.** The cover letter states only profile data and the
  apartment facts you wrote down.

---

## Setup

Requires Python 3.11+ (macOS or Linux; Windows via WSL).

```bash
git clone https://github.com/evgraph/bewerbungsmappe_template.git bewerbungsmappe
cd bewerbungsmappe
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest -q                       # sanity check

.venv/bin/bewerbungsmappe init --tenant erika --tenant max   # creates my/
```

Then:

1. **Profile** — fill in `my/profile.yaml` (started from
   `tool/examples/profile.example.yaml`; replace every value).
2. **Documents** — put originals into `my/documents/_originals/<category>/`
   (`Passport_<Name>.pdf`, `SCHUFA_<Name>.pdf`, `payslips/<name>/Payslip_YYYY-MM-DD.pdf`,
   `Meldebescheinigung_<Name>.pdf`, `Arbeitsvertrag_<Name>.pdf`,
   `*Mietschuldenfreiheit*.pdf`), adjust `my/documents/redaction.yaml`, then
   `.venv/bin/python tool/scripts/redact_profile.py`.
3. **Default Selbstauskunft** — download ImmoScout24's free form from the
   [Mieterselbstauskunft page](https://www.immobilienscout24.de/wissen/mieten/mieterselbstauskunft.html)
   ("Vorlage Mieterselbstauskunft"), save it as `my/forms/selbstauskunft.pdf`, and
   run `.venv/bin/bewerbungsmappe inspect-template`. `✓ mapping matches template`
   → ready. Drift → ImmoScout changed the form; onboard it like a landlord form.

`WeasyPrint` (nicer cover-letter typography) is optional:
`pip install -e ".[pdf]"` plus system pango (`brew install pango`).

---

## Usage

```bash
B=.venv/bin/bewerbungsmappe
A=my/applications/2026-12-01_musterallee-10/apartment.yaml   # from tool/examples/apartment.example.yaml

$B validate "$A"          # check everything, generate nothing
$B list-documents "$A"    # found / missing / ambiguous documents
$B create "$A"            # → my/output/<application_id>/…pdf
$B create "$A" --overwrite
$B inspect-template [my/forms/<form>.pdf] [--mapping …]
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
- `my/documents/` holds the **redacted** copies packages are built from (ID numbers, CAN, residence-permit serial, Steuer-ID, SV-Nr. and IBANs removed). Unredacted originals live in `my/documents/_originals/` (same sub-paths); any folder whose name contains "original" is never selected. Only `my/documents/` is searched — never `applications/`, `forms/` or `output/`.

**Your responsibility:** disk encryption and backups of `my/`. See
`tool/docs/architecture.md`.

---

## Helper scripts (`tool/scripts/`)

| Script | Purpose |
|---|---|
| `measure_form.py <form.pdf> [--png DIR]` | Coordinates of labels, underlines, ☐ boxes and table cells in a flat form (+ grid PNGs). |
| `build_form_template.py my/forms/<id>.fields.yaml <form.pdf> [--preview DIR] [--check-mapping]` | Stamp widgets onto a flat landlord form → `my/forms/<id>.pdf`. |
| `fill_external_form.py fields\|fill …` | Landlord's own *fillable* form: list fields + skeleton mapping (`--id <id>` → `my/forms/<id>.mapping.yaml`), then fill from the profile. |
| `redact_profile.py` | `my/documents/_originals/` → redacted `my/documents/`, driven by `my/documents/redaction.yaml`, always re-verified. |
| `check_package.py <package.pdf> [--png DIR]` | Final check before sending: readable IBAN / Steuer-ID / SV-Nr., duplicate pages, size, contact sheets. |

Landlord forms are added **on demand** (skill *add-landlord-form*) into
`my/forms/`; use one with `selbstauskunft_template: "<id>"` in an apartment.yaml.

## Claude skills

`.claude/skills/` holds step-by-step workflows for Claude (Claude Code /
Cowork pick them up automatically in this repo):

- **new-flat-application** — listing → `apartment.yaml` → validate → create →
  review → `check_package` → log.
- **add-landlord-form** — support a new landlord form (flat or fillable).
- **redact-documents** — refresh and verify the redacted documents.

## Development

```bash
.venv/bin/python -m pytest        # synthetic fixtures only
.venv/bin/ruff check tool
```

No real passports, SCHUFA, or payslips are ever used as fixtures. The tests
build a synthetic data root (including a synthetic fillable form) on a tmp path.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `No data folder found` | Run `bewerbungsmappe init`, or set `BEWERBUNGSMAPPE_DATA_ROOT` / `--data-root`. |
| `Selbstauskunft template not found` | Put the blank ImmoScout24 form at `my/forms/selbstauskunft.pdf`. |
| `Selbstauskunft template changed …` | The form's fields differ from the mapping. Run `inspect-template` and review `immoscout24_v1.mapping.yaml` before trusting output. |
| `only N distinct monthly payslip period(s)` | Name payslips `Payslip_YYYY-MM-DD.pdf`, one per month. |
| `Output already exists` | Re-run with `--overwrite`. |
| Letter looks plain | WeasyPrint not installed; see Installation. |

See `tool/docs/` for architecture and the full Selbstauskunft field specification.
