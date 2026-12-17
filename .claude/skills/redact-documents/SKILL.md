---
name: redact-documents
description: Produce and verify redacted copies of the personal documents the Bewerbungsmappe is built from (ID scans, payslips, bank proofs), or check a finished package for leaked IBAN / Steuer-ID / SV-Nr. Use when new payslips or ID scans arrive, before the first application of a month, or when check_package reports a leak.
---

# Redact documents

Layout (all inside `docs/`, gitignored — see `docs/README.md`):

```
docs/_originals/<category>/…   unredacted originals (never selected for a package)
docs/redaction.yaml            what to do with each original
docs/<category>/…              redacted copies — what packages are built from
```

Any folder whose name contains "original" is excluded from package building.

## Privacy

- Never print a number you are removing. Scripts report file/page and counts only.
- Don't look at ID scans or payslips unless the user agrees — for box positions,
  either they read coordinates off the grid PNG, or they explicitly OK you viewing it.
- `redaction.yaml` reveals where numbers sit on their scans — it stays in `docs/`.

## Steps

1. **Put originals in place.** New file → `docs/_originals/<category>/`
   with the naming the package expects (`Payslip_YYYY-MM-DD.pdf` under
   `payslips/<name>/`, `SCHUFA_<Name>.pdf`, `Passport_<Name>.pdf`, …).
   Non-PDF scans (JPG) → convert to PDF first.

2. **Config** `docs/redaction.yaml` (`bewerbungsmappe init` copies it from
   `tool/examples/redaction.example.yaml`).
   - `text_redact`: globs for text PDFs (payslips, bank/Umsatz proofs) — real text
     removal of full IBANs (last 4 kept), Steuer-IDs, SV-Nr.; extra `patterns` if
     a document carries other numbers (Steuernummer, Personalnummer, …).
   - `scans`: every scanned ID document. Boxes (PDF points) over numbers that must
     go (ID/CAN on a Personalausweis, residence-permit serial), then the whole
     page is flattened to one image so nothing underneath survives. `[]` = flatten
     only. Find positions with
     `.venv/bin/python tool/scripts/measure_form.py <scan.pdf> --png /tmp/scan_grid`.
   - photos (JPG/PNG in `photo/` and `haustier/`) are copied as they are; any
     other JPG is skipped — convert ID scans to PDF first.
   - everything else is copied unchanged (SCHUFA, Anmeldung, contracts) — say so if
     a copied file obviously contains an ID/tax number and add it to a list.

3. **Run.**
   ```bash
   .venv/bin/python tool/scripts/redact_profile.py
   ```
   (defaults: `docs/_originals` → `docs`, config
   `docs/redaction.yaml`). Prints one line per file (scan / text / copy /
   SKIP), then re-verifies the output: exit 1 on any readable full IBAN, Steuer-ID,
   SV-Nr., or a scan that still has a text layer. `note …` lines (IBAN in a
   letterhead footer — the insurer's / bank's own) are informational.
   `WARN scans.<x> matches no file` means a typo in the config.

4. **Look.** The user opens the redacted scans and one payslip per tenant to
   confirm the boxes cover the right spots (machine checks can't judge scans).

5. **Packages.** Already-built packages are NOT updated. Re-run `create
   --overwrite` for any application still to be sent, then
   `tool/scripts/check_package.py`. To audit old packages:
   ```bash
   for f in applications/*/package/*.pdf; do .venv/bin/python tool/scripts/check_package.py "$f" | tail -1; done
   ```

Verify only (e.g. after adding files by hand):
`.venv/bin/python tool/scripts/redact_profile.py --verify-only`
