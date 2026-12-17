# Architecture

## Overview

A small, modular Python package. The pipeline is linear and each stage is
independently testable.

```
cli.py           Typer commands (validate / create / list-documents / inspect-template)
  ├─ config.py       data-root resolution + ApartmentConfig (pydantic)
  ├─ profile.py      Profile / Tenant / Household (pydantic) — the one source of truth
  ├─ documents.py    DocumentResolver: naming conventions, payslip selection, ambiguity
  ├─ manifest.py     maps enabled categories → resolved files, in order
  ├─ selbstauskunft.py  reviewed field mapping → deterministic AcroForm fill + drift check
  ├─ begleitschreiben.py Jinja2 template → PDF (WeasyPrint, pypdf fallback)
  ├─ validation.py   errors vs warnings; runs before any generation
  └─ merge.py        ordered assembly, JPG→PDF, temp-then-move, reopen verification
```

## Key design decisions

### One authoritative profile
Every personal fact lives once in `profile.yaml`. Apartment configs hold only
apartment-specific facts. This satisfies the "no duplicated fact" requirement
and keeps corrections single-point.

### Data-root layout & per-tenant payslips
Source documents are discovered only under `my/documents/{passports,
schufa,payslips/<tenant>,mietschuldenfreiheit,…}/`; the default form is
`my/forms/selbstauskunft.pdf`. The layout is defined in one place,
`tool/src/bewerbungsmappe/paths.py`.
Each tenant's payslip folder (`payslip_dir`) and required period count
(`payslip_count`) are set in their profile entry, so a recently started job can
require fewer payslips (reported as a warning) without weakening the rule for
the other tenant. `archive/` and `… DO NOT SEND` folders are never selected.

### Deterministic Selbstauskunft filling
The ImmoScout24 *Mieterselbstauskunft* is a fillable **AcroForm** (3 pages).
Filling is driven entirely by `tool/templates/selbstauskunft/immoscout24_v1.mapping.yaml`,
a human-reviewed spec: each field → explicit source path + formatter + required
flag. No AI, no heuristics. See `document-specifications.md`.

**Template quirk (important):** this specific PDF has a corrupted AcroForm
`/Fields` array — `pypdf.get_fields()` reports only 56 of the 78 real widgets,
and `update_page_form_field_values()` silently fills nothing. The tool therefore
works off the **page-annotation widgets** (all 78), sets `/V` directly, drops
stale `/AP` appearance streams, rebuilds `/Fields`, and sets `NeedAppearances`
so viewers re-render. `inspect-template` counts widgets the same way, so drift
detection is accurate. If a future template version changes the widget set, the
mapping's `expected_field_count` / names won't match and generation is blocked
until the mapping is re-reviewed.

### Blanks stay blank
A missing value resolves to `None` and the field is left empty — never coerced
to "Nein"/0/"". Legally sensitive fields (previous landlord, reason for
termination, financial obligations, marital status) are flagged `review: true`
and surfaced in the `create` summary so a human confirms them.

### Safe assembly
- Sources are read-only; never modified.
- ID images are converted to PDF in a temp dir (via Pillow).
- Output is written to a temp file in the destination dir, re-opened, and
  page-count-verified before `os.replace` moves it into place.
- Existing packages are never overwritten without `--overwrite`.

### Errors vs warnings
`validate` / `create` separate blocking **errors** (missing mandatory doc,
missing required field, duplicate payslip month) from **warnings** (unverifiable
payslip period, omitted optional letter paragraph, template field count drift).
`create` refuses to run while any error remains. Messages name the field or
document, never its value.

## Privacy boundary & operational assumptions

- The tool makes **no network calls**. All libraries operate locally.
- Synology Drive / NAS **sync and backup** are assumed to be configured by the
  user; the tool neither manages nor verifies them. It only reads from and
  writes under the configured data root.
- NAS **access control and encryption** remain the user's responsibility. A
  locally executed tool does not itself secure the NAS.
- The repo ships synthetic data only; `.gitignore` is the backstop that keeps
  real documents and generated packages out of version control.

## Testing

`pytest` with synthetic fixtures (`tests/conftest.py`) builds a complete fake
data root on a tmp path, including a **synthetically generated fillable form**
that mirrors the real field set. Tests assert behavior (values written, order,
page counts, refusal to overwrite, no sensitive values in errors), not mere file
existence. No real personal documents are ever used.
