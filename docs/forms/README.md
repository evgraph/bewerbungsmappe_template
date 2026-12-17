# docs/forms/ — Selbstauskunft and landlord forms

- `selbstauskunft.pdf` — the free ImmoScout24 *Mieterselbstauskunft*
  (default form; mapping ships in `tool/templates/selbstauskunft/`). Check it with
  `bewerbungsmappe inspect-template`.
- Landlord forms you add (skill **add-landlord-form**), per form `<id>` = `<landlord>_v1`:
  - `<id>.fields.yaml` — where the builder stamps fillable widgets onto a *flat* PDF
    (format: docstring of `tool/src/bewerbungsmappe/form_builder.py`; coordinates
    from `tool/scripts/measure_form.py <form.pdf> --png DIR`);
  - `<id>.mapping.yaml` — which profile/apartment value goes into which field;
  - `<id>.pdf` — the built fillable template
    (`tool/scripts/build_form_template.py docs/forms/<id>.fields.yaml <landlord.pdf>`).

Use one in an application with `selbstauskunft_template: "<id>"`.
