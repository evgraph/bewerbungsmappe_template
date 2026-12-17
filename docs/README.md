# docs/ — everything about you

Yours, **never committed** (only this skeleton is tracked — see `.gitignore`).
Run `bewerbungsmappe init --tenant <name> [--tenant <name>]` once to add the
per-person payslip folders and the starter `profile.yaml` / `redaction.yaml`.

```
docs/
├── profile.yaml            every personal fact, once (start: tool/examples/profile.example.yaml)
├── redaction.yaml          what to black out on which original
├── _originals/<category>/  unredacted originals — never put into a package
├── photo/ passports/ schufa/ payslips/<name>/ mietschuldenfreiheit/
│   anmeldung/ work_contract/ haustier/      redacted copies (built by redact_profile.py)
└── forms/
    ├── selbstauskunft.pdf  the ImmoScout24 Mieterselbstauskunft (default form)
    └── <landlord>_v1.*     landlord forms you add: .fields.yaml, .mapping.yaml, .pdf
```

File names the tool looks for (case-insensitive): `Passport_<Name>.pdf`,
`SCHUFA_<Name>.pdf`, `Payslip_YYYY-MM-DD.pdf` (one per month, in
`payslips/<name>/`), `Meldebescheinigung_<Name>.pdf`, `Arbeitsvertrag_<Name>.pdf`,
`*Mietschuldenfreiheit*.pdf`. `<Name>` must contain the `doc_slug` from your profile.
`photo/` takes any JPG/PNG/PDF (e.g. a photo of the two of you); it goes right
after the cover letter when an application sets `documents: photo: true`.
Photos (and pet photos in `haustier/`) are copied as they are by `redact_profile.py`.

Workflow: originals into `_originals/<category>/` → adjust `redaction.yaml` →
`python tool/scripts/redact_profile.py` → redacted copies appear in `<category>/`.
