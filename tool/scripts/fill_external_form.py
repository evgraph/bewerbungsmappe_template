#!/usr/bin/env python3
"""Fill a landlord's OWN fillable PDF form (Heimstaden, BUWOG, …) from the profile.

Step 1 — see what the form asks and write a starting mapping:

    python tool/scripts/fill_external_form.py fields <form.pdf>
    python tool/scripts/fill_external_form.py fields <form.pdf> --id <landlord>_v1
        → writes the skeleton mapping docs/forms/<landlord>_v1.mapping.yaml

Step 2 — edit the mapping (point fields at profile/apartment paths), then fill:

    python tool/scripts/fill_external_form.py fill <form.pdf> \\
        --mapping docs/forms/<landlord>_v1.mapping.yaml \\
        --apartment applications/<id>/apartment.yaml \\
        [--data-root DIR] [--out FILE] [--overwrite]

The filled form defaults to ``<form-stem>_ausgefuellt.pdf`` next to the
apartment.yaml. Sign it, save as ``…_unterschrieben.pdf``, and prepend it to the
package (or set `selbstauskunft: false` and put it first by hand).

The form is opened read-only. `fields` never prints field values — only
whether a field is already filled. Radio groups are listed but not filled.
Exit codes: 0 ok · 1 missing required / drift · 2 usage error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bewerbungsmappe.external_form import describe_fields, skeleton_mapping


def cmd_fields(a: argparse.Namespace) -> int:
    fs = describe_fields(a.pdf)
    if not fs:
        print("no form fields — this is a flat PDF: use tool/scripts/measure_form.py and "
              "tool/scripts/build_form_template.py instead (skill: add-landlord-form)")
        return 1
    print(f"{len(fs)} widgets in {a.pdf.name}")
    print(f"{'p':>2}  {'kind':9} {'filled':6} {'name':34} label")
    for f in fs:
        print(f"{f.page + 1:>2}  {f.kind:9} {'yes' if f.has_value else '':6} {f.name[:34]:34} {f.label}")
    radios = sorted({f.name for f in fs if f.kind == "radio"})
    if radios:
        print(f"\nradio groups (tick by hand): {', '.join(radios)}")
    if a.id and not a.mapping_out:
        from bewerbungsmappe.config import ConfigError, resolve_data_root
        from bewerbungsmappe.paths import forms_dir

        try:
            a.mapping_out = forms_dir(resolve_data_root(a.data_root)) / f"{a.id}.mapping.yaml"
        except ConfigError as e:
            print(f"config error: {e}", file=sys.stderr)
            return 2
    if a.mapping_out:
        if a.mapping_out.exists() and not a.overwrite:
            print(f"refusing to overwrite {a.mapping_out} (use --overwrite)", file=sys.stderr)
            return 2
        tid = a.id or a.mapping_out.name.removesuffix(".mapping.yaml")
        tid, _, ver = tid.rpartition("_") if "_v" in tid else (tid, "", "v1")
        a.mapping_out.parent.mkdir(parents=True, exist_ok=True)
        a.mapping_out.write_text(skeleton_mapping(fs, tid, ver or "v1", a.pdf.name))
        print(f"\nskeleton mapping -> {a.mapping_out}")
    return 0


def cmd_fill(a: argparse.Namespace) -> int:
    from bewerbungsmappe.config import ConfigError, load_apartment, resolve_data_root
    from bewerbungsmappe.profile import load_profile
    from bewerbungsmappe.selbstauskunft import Mapping, fill_selbstauskunft, inspect_template

    try:
        root = resolve_data_root(a.data_root)
        apt = load_apartment(a.apartment)
        from bewerbungsmappe.paths import PROFILE_FILE, profile_path

        prof_path = profile_path(root)
        if not prof_path.is_file():
            alt = a.apartment.parent / PROFILE_FILE
            prof_path = alt if alt.is_file() else prof_path
        profile = load_profile(prof_path)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    mapping = Mapping.load(a.mapping)
    insp = inspect_template(a.pdf, mapping)
    if insp.mapped_not_in_template:
        print(f"ERROR mapping names fields the form does not have: "
              f"{insp.mapped_not_in_template[:8]}", file=sys.stderr)
        return 1
    radios = {f.name for f in describe_fields(a.pdf) if f.kind == "radio"}
    if radios & {f.name for f in mapping.fields if f.source}:
        print(f"ERROR radio groups cannot be filled automatically: "
              f"{sorted(radios & {f.name for f in mapping.fields})}", file=sys.stderr)
        return 1
    out = a.out or a.apartment.parent / f"{a.pdf.stem.removesuffix('_blanko')}_ausgefuellt.pdf"
    if out.exists() and not a.overwrite:
        print(f"refusing to overwrite {out.name} (use --overwrite)", file=sys.stderr)
        return 2
    if out.resolve() == a.pdf.resolve():
        print("output must differ from the input form", file=sys.stderr)
        return 2
    try:
        res = fill_selbstauskunft(a.pdf, mapping, {"profile": profile, "apartment": apt}, out)
    except ValueError as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1
    print(f"wrote {out}")
    print(f"filled {len(res.values)} field(s); left blank {len(res.blanks)}")
    if insp.template_not_in_mapping:
        print(f"unmapped (blank): {len(insp.template_not_in_mapping)} field(s)")
    for label, _ in res.review_items:
        print(f"REVIEW {label}")
    if radios:
        print(f"tick by hand: {', '.join(sorted(radios))}")
    print("next: open it, check every page, sign, save as …_unterschrieben.pdf")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fields", help="list fields, optionally write a skeleton mapping")
    f.add_argument("pdf", type=Path)
    f.add_argument("--mapping-out", type=Path)
    f.add_argument("--id", help="template id, e.g. acme_v1 (writes docs/forms/<id>.mapping.yaml)")
    f.add_argument("--data-root", type=Path)
    f.add_argument("--overwrite", action="store_true")
    g = sub.add_parser("fill", help="fill the form from profile + apartment")
    g.add_argument("pdf", type=Path)
    g.add_argument("--mapping", type=Path, required=True)
    g.add_argument("--apartment", type=Path, required=True)
    g.add_argument("--data-root", type=Path)
    g.add_argument("--out", type=Path)
    g.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    if not a.pdf.is_file():
        print(f"not found: {a.pdf}", file=sys.stderr)
        return 2
    return cmd_fields(a) if a.cmd == "fields" else cmd_fill(a)


if __name__ == "__main__":
    raise SystemExit(main())
