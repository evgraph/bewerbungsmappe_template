# Landlord form field specs

One `<landlord>_v<n>.fields.yaml` per landlord form you have onboarded
(skill **add-landlord-form**). Each spec says where `scripts/build_form_template.py`
stamps fillable widgets onto the landlord's flat PDF; widget names match
`templates/selbstauskunft/<landlord>_v<n>.mapping.yaml`.

Format: see the docstring of `src/bewerbungsmappe/form_builder.py`.
Coordinates come from `scripts/measure_form.py <form.pdf> --png DIR`.

The built template PDF is not committed (it is a copy of the landlord's form);
rebuild it on a new machine with the spec and the landlord's original PDF.
