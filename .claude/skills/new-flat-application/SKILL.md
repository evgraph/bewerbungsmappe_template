---
name: new-flat-application
description: Turn a flat listing (exposé PDF, portal link or landlord e-mail) into a finished, checked Bewerbungsmappe PDF with this repo — apartment.yaml, form choice, validate, create, review, final check, log. Use when the user wants to apply for a flat, has a viewing, or needs documents for an address.
---

# New flat application

Goal: one ordered, verified PDF for one flat, built only from stated facts.
Personal facts live once in `docs/profile.yaml`; this skill only
ever writes **apartment** facts.

## Ground rules (from the project — do not bend)

- **Nothing invented.** Every value in `apartment.yaml` comes from the exposé,
  the listing or the landlord's message. Unknown → leave the key out and list it
  under "CONFIRM before sending". `reason_fit` / `highlights` only with the user's words.
- **Blanks stay blank.** Never fill a yes/no declaration, a previous landlord or
  a termination reason that the profile doesn't hold explicitly.
- **Never print personal values** (IDs, IBAN, Steuer-ID, income, birth data) in
  chat or logs. Talk about fields by name.
- **Don't open personal PDFs/scans visually** (passports, payslips, SCHUFA) unless
  the user asks. Blank landlord forms and exposés are fine to look at.
- Work on the user's computer, in `docs/` and `applications/`; don't upload personal files anywhere.

## Setup

```bash
cd <repo>                          # this repository; data in docs/ + applications/ (see their READMEs)
BM=".venv/bin/bewerbungsmappe"     # or `bewerbungsmappe` if installed
```

## Steps

1. **Folder.** `applications/<YYYY-MM-DD>_<street-slug>/` (date = today, slug like
   `musterallee-10`). Save the exposé / form PDFs from the landlord there.

2. **apartment.yaml.** Start from `applications/_example_2026-12-01_musterallee-10/apartment.yaml` (fully commented). Header comment
   records the source: portal + listing ID, landlord/agent + contact, viewing
   date/time, where to send the documents, anything said about the form.
   Fill only stated keys: `application_id` (= slug), `object_address_line1/2`,
   `landlord_name`, `listing_url`, `immobilientyp`, `geschoss_lage`,
   `flaeche_qm`, `zimmer`, `ausstattung`, `mietbeginn`, `einzugstermin`,
   `nettokaltmiete_eur`, `betriebskosten_eur`, `heizkosten_eur`,
   `gesamtmiete_eur`, `kaution_eur`, `besichtigt`, `besichtigung_details`,
   `ort`, `output_filename` (`Bewerbungsmappe_<Street-Nr>_<Surnames>.pdf`), `notes`.
   Leave `datum` unset when the user signs by hand (date fields stay blank).
   End with a `# CONFIRM before sending:` list of what the listing didn't say.

3. **Which Selbstauskunft?**

   | Situation | Do |
   |---|---|
   | No landlord form asked for (most portal listings) | default **ImmoScout24** form — nothing to set; it is read from `docs/forms/selbstauskunft.pdf` (see the repo README) |
   | Landlord already added before (`docs/forms/<id>.mapping.yaml` exists) | `selbstauskunft_template: "<id>"` |
   | Landlord sent their **own form, flat PDF** | run skill **add-landlord-form** (flat branch), then as above |
   | Landlord sent their **own fillable form** | skill **add-landlord-form** (fillable branch) → `tool/scripts/fill_external_form.py fill …`; the user signs it as `…_unterschrieben.pdf`; set `selbstauskunft: false` and put the signed form first |

   Landlord forms are added **on demand** — the repo ships none besides the
   ImmoScout24 mapping.

   Dog: if the landlord has a pet-permission form, `haustierantrag_template` +
   `documents.haustierantrag: true`; enclose proofs with `haustier_nachweise: true`.

4. **Documents + order.** Usual setup (per-tenant blocks):

   ```yaml
   order_preset: per_tenant_blocks
   documents:
     begleitschreiben: false        # true only if the user wants a cover letter
     photo: false                   # true: applicant photo from docs/photo/ after the letter
     selbstauskunft: true
     schufa: false                  # combined variants off …
     id_copies: false
     mietschuldenfreiheit: true
     payslips_tenant1: true
     payslips_tenant2: true
     id_copies_tenant1: true        # … per-tenant variants on
     anmeldung_tenant1: true
     schufa_tenant1: true
     employment_contract_tenant1: true
     id_copies_tenant2: true
     anmeldung_tenant2: true
     schufa_tenant2: true
     employment_contract_tenant2: true
     haustier_nachweise: true
   ```

   Only switch off what the landlord explicitly doesn't want. A category that is on
   but not in the order is reported as a warning — fix it, don't ignore it.

5. **Validate.** `$BM validate <apartment.yaml>` then `$BM list-documents <apartment.yaml>`.
   Errors block; fix the cause (missing file, payslip month gap, missing required
   profile field — ask the user for the value, never guess). If payslips are older than
   ~6 weeks, ask whether new ones exist → skill **redact-documents** first.

6. **Create.** `$BM create <apartment.yaml>` → `package/` next to the
   apartment.yaml (add `--overwrite` only when the user asked to regenerate).
   Copy every `REVIEW …` line into the chat as a short checklist (labels only) and get the user's OK — these carry legal weight.

7. **Final check.**
   ```bash
   .venv/bin/python tool/scripts/check_package.py applications/<flat>/package/<file>.pdf \
       --png applications/<flat>/package/_check
   ```
   Any ERROR → stop and fix (usually an unredacted source → redact-documents).
   Footer-IBAN warnings on a landlord's form are expected. Tell the user where the
   contact sheets are; they do the visual pass.

8. **Hand-off.** Tell the user the package path and the CONFIRM list. If they want an
   e-mail to the landlord, draft it (don't send) with the PDF name and the
   viewing reference.

9. **Log it (optional).** If the user keeps an application tracker (spreadsheet,
   database, notes), record that documents were sent — only once they confirm
   they actually sent them.

## Done when

`validate` clean · package created · REVIEW items confirmed · `check_package` OK ·
the user knows the CONFIRM list and the package path.
