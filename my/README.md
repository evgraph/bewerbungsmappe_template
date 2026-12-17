# my/ — your part of the repo

Everything in here is yours and **never committed** (see `.gitignore`).
Create the layout with `bewerbungsmappe init --tenant <name> [--tenant <name>]`.

```
my/
├── profile.yaml                  every personal fact, once (start: tool/examples/profile.example.yaml)
├── documents/
│   ├── _originals/<category>/    unredacted originals — never put into a package
│   ├── passports/ schufa/ payslips/<name>/ mietschuldenfreiheit/
│   │   anmeldung/ work_contract/ haustier/     redacted copies (built by redact_profile.py)
│   └── redaction.yaml            what to black out on which original
├── forms/
│   ├── selbstauskunft.pdf        the ImmoScout24 Mieterselbstauskunft (default form)
│   └── <landlord>_v1.*           landlord forms you add: .fields.yaml, .mapping.yaml, .pdf
├── applications/<date>_<street>/apartment.yaml   one folder per flat
└── output/<application_id>/      generated Bewerbungsmappe PDFs
```

File names the tool looks for (case-insensitive): `Passport_<Name>.pdf`,
`SCHUFA_<Name>.pdf`, `Payslip_YYYY-MM-DD.pdf` (one per month, in
`payslips/<name>/`), `Meldebescheinigung_<Name>.pdf`, `Arbeitsvertrag_<Name>.pdf`,
`*Mietschuldenfreiheit*.pdf`. `<Name>` must contain the `doc_slug` from your profile.

Want this folder somewhere else (e.g. an encrypted disk)? Move it and set
`BEWERBUNGSMAPPE_DATA_ROOT`, or `data_root:` in `~/.config/bewerbungsmappe/settings.yaml`.
