# Document specifications

## Source document inventory (from real-document inspection)

| Category | Format observed | Pages | Notes |
|---|---|---|---|
| Mieterselbstauskunft (ImmoScout24) | **Fillable AcroForm PDF** | 3 | 78 text widgets, 0 checkboxes. Filled deterministically. |
| Begleitschreiben | generated | 1 | Produced by the tool from a template. |
| Photo *(optional)* | JPG / PNG / PDF | 1 each | Every file in `docs/photo/`, right after the letter. Images auto-converted. |
| SCHUFA (per tenant) | flat PDF | 2 each | Included as-is. |
| Mietschuldenfreiheitsbescheinigung | flat PDF (signed) | 1 | Included as-is. |
| Payslips, tenant 1 | PDF, one multi-month file **or** dated files | varies | Period from filename. |
| Payslips, tenant 2 | PDF, one file per pay date | 1 each | `Payslip_YYYY-MM-DD.pdf`. |
| ID copies | PDF **and** JPG | 1 each | "Passport" in the brief = national ID. JPG auto-converted to PDF. |
| Account statements *(optional)* | flat PDF | varies | Off by default. |
| Employment contract *(optional)* | flat PDF | varies | Off by default. |

Checkboxes: **none** in the Selbstauskunft — every question is a text field, so
there is no checkbox state to map.

## Selbstauskunft field mapping

The authoritative, machine-readable mapping is
`tool/templates/selbstauskunft/immoscout24_v1.mapping.yaml`. Each entry records:

- `name` — exact AcroForm widget name (as it appears on the page annotation),
- `label` — the original German label, verbatim,
- `page`, `tenant` (`t1`/`t2`/`household`/`apartment`),
- `source` — dotted path into `profile.yaml` or `apartment.yaml`,
- `format` — one of `text`, `date_de` (`DD.MM.YYYY`), `euro` (`1.450 €`),
  `euro_plain` (`1.450`), `integer`,
- `required` — error if missing,
- `review` — surfaced for human confirmation when filled (sensitive/legal).

### Formatting rules
- **Dates** → `DD.MM.YYYY` (German).
- **Money** → German grouping with `.` thousands separator; `euro` appends ` €`.
- **Integers** → plain digits.
- **Unknown** → field left blank. Never "Nein"/0/"".

### Fields requiring human review (`review: true`)
Name/Vorname, Familienstand, previous landlord lines, net income, pets, reason
current tenancy was terminated (`wegen`), and all three financial-obligation
lines (Teilzahlungen, Darlehen, Sonstige). These carry legal weight; `create`
prints them so a human confirms before sending.

### Open questions (documented, not auto-resolved)
1. **`wegen`** (reason current tenancy terminated): left blank unless
   `profile.household.kuendigung_grund` is explicitly set.
2. **Signature fields** (`Mietinteressentin_3/_4`): filled with the typed name
   from `profile.*.unterschrift_name`, or left blank for a wet/digital signature
   added after generation.
3. **Mietsicherheit** defaults to `apartment.kaution_eur`. Confirm the full
   deposit can be provided, otherwise set explicitly.
4. **Previous-landlord fields** are legally optional (the applicant may decline
   without consequence) — blank by default.

## Template-version handling

`inspect-template <form.pdf>` lists the form's widgets and diffs them against the
mapping, reporting:
- *mapped but not in template* → **error-level drift** (mapping is stale),
- *in template but not mapped* → **warning** (new fields to review),
- field-count mismatch vs `expected_field_count` → **warning**.

If a new template version appears, re-run `inspect-template`, update the mapping,
and have it reviewed before generating real packages.
