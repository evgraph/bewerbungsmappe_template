---
name: add-landlord-form
description: Support a new landlord's Selbstauskunft / Mietantrag / pet-permission form in the Bewerbungsmappe repo — flat PDFs get measured, stamped with widgets and mapped; already-fillable PDFs get a mapping and are filled directly. Use when a landlord sends their own form.
---

# Add a landlord form

First decide which kind of PDF it is:

```bash
.venv/bin/python scripts/fill_external_form.py fields <form.pdf>
```

- Prints fields → **fillable** form → section B.
- "no form fields" → **flat** form (scanned or plain PDF) → section A.

Blank landlord forms contain no personal data — fine to render and look at.
Naming: `<landlord>_v1` (bump `v2` when the landlord changes the form; keep v1).

## A. Flat form → fillable template

1. **Measure.**
   ```bash
   .venv/bin/python scripts/measure_form.py <form.pdf> --png /tmp/<id>_measure
   ```
   Gives per page: text lines (labels) with bboxes, `UNDERLINES [x0, x1, y]`,
   `BOXES center [cx, cy]` (☐ glyphs and `[ ]` brackets, with the label next to
   them), `CELLS` from the table grid. Look at the grid PNGs to understand the
   layout. Pages marked "nicht zurücksenden" / info pages → leave them out with
   `keep_pages`.

2. **Spec** `forms/<id>.fields.yaml` (format: docstring of
   `src/bewerbungsmappe/form_builder.py`; `tests/conftest.py::landlord_form` is a
   minimal working example).
   - underline field → `line: [x0, x1, y]` straight from UNDERLINES
   - table cell → `rect: [x0, y0, x1, y1]` a little inside the CELL
   - checkbox → `center: [cx, cy]` straight from BOXES
   - narrow cell with long text → `fontsize: 0` (auto-fit) or a fixed small size
   - names: `obj_*` (apartment), `t1_*` / `t2_*` (tenants), `*_ja` / `*_nein` pairs.
   Only stamp what the profile can answer. Personal judgement questions (income
   thresholds, WBS, max. budget, "Ausweis vorgelegt") stay unstamped — note them
   in the spec header.

3. **Build + look.**
   ```bash
   .venv/bin/python scripts/build_form_template.py forms/<id>.fields.yaml <form.pdf> \
       --preview /tmp/<id>_preview
   ```
   Open every preview PNG: each red box shows its own name; checkboxes are ticked.
   Fix coordinates until nothing overlaps printed text or sits off its line.

4. **Mapping** `templates/selbstauskunft/<id>.mapping.yaml` — start from
   `immoscout24_v1.mapping.yaml` (or a landlord mapping added earlier). Rules:
   - every field: `name`, verbatim German `label`, `page` (1-based), `tenant`,
     `source` (dotted path into `profile` / `apartment`, or `null` = always
     blank), `format`, `required`, `review`.
   - yes/no: `check_ja` / `check_nein` on a tri-state profile key — `None` leaves
     both boxes empty. A question that is broader or different from an existing
     one gets its **own** key in `profile.Declarations` (see the existing keys);
     never derive it from a similar question.
   - mark `review: true` for name, Familienstand, income, previous landlord,
     termination reason, debts/obligations, every declaration.
   - new profile keys: add to `src/bewerbungsmappe/profile.py` and
     `config/profile.example.yaml` (synthetic values), then ask the user for the
     real answers — never fill them yourself.
   ```bash
   .venv/bin/python scripts/build_form_template.py forms/<id>.fields.yaml <form.pdf> --check-mapping
   .venv/bin/bewerbungsmappe inspect-template templates/selbstauskunft/<id>.pdf \
       --mapping templates/selbstauskunft/<id>.mapping.yaml
   ```
   Both must report no drift.

5. **Test.** `.venv/bin/python -m pytest -q` — `tests/test_form_builder.py`
   automatically rebuilds every spec against its committed template and checks
   that every mapped field has a widget. Then a real dry run: set
   `selbstauskunft_template: "<id>"` (or `haustierantrag_template`) in the
   apartment.yaml, `validate`, `create`, and have her look at the filled pages.

6. **Commit** the spec and the mapping. The template PDF is a copy of the
   landlord's form: keep it local (it is rebuilt from the spec + the original PDF)
   unless the landlord's terms allow redistributing it. Never commit a filled form.

## B. Already-fillable form

1. ```bash
   .venv/bin/python scripts/fill_external_form.py fields <form_blanko.pdf> \
       --mapping-out templates/selbstauskunft/<id>.mapping.yaml --id <id>
   ```
   The skeleton lists every field with a guessed label and `source: null`.
2. Edit the mapping exactly like A.4 (same rules, same formats). Fields with
   generic names (`Text16`) — use the printed label and page position to tell
   tenant 1 / tenant 2 apart. Signature and signer-date fields stay `null`.
   Radio groups are reported and must be ticked by hand.
3. ```bash
   .venv/bin/python scripts/fill_external_form.py fill <form_blanko.pdf> \
       --mapping templates/selbstauskunft/<id>.mapping.yaml \
       --apartment <data_root>/applications/<app>/apartment.yaml
   ```
   → `<form>_ausgefuellt.pdf` next to the apartment.yaml. Relay the REVIEW labels
   and the "tick by hand" list. She checks, signs, saves `…_unterschrieben.pdf`.
4. Commit only the mapping (not the landlord's PDF if it is application-specific).
