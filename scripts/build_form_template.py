#!/usr/bin/env python3
"""Build a fillable template from a flat landlord PDF using a field spec.

    python scripts/build_form_template.py forms/<id>.fields.yaml <landlord-flat.pdf>
        [--out PATH]        write somewhere else than the spec's `output:`
        [--preview DIR]     also render PNGs with every widget labelled
        [--check-mapping]   diff widget names against templates/selbstauskunft/<id>.mapping.yaml

Replaces the former per-landlord build_<x>_template.py scripts: everything
form-specific is in forms/<id>.fields.yaml (see src/bewerbungsmappe/form_builder.py
for the spec format). Typical loop when onboarding a new form:

    python scripts/measure_form.py landlord.pdf --png /tmp/measure     # find coordinates
    $EDITOR forms/<id>.fields.yaml                                    # place widgets
    python scripts/build_form_template.py forms/<id>.fields.yaml landlord.pdf --preview /tmp/prev
    # look at /tmp/prev/*.png, adjust, repeat

Exit codes: 0 ok · 1 widgets missing / mapping drift · 2 usage error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from bewerbungsmappe.form_builder import (
    SpecError,
    build_template,
    load_spec,
    missing_widgets,
    render_preview,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("source", type=Path, help="the landlord's flat PDF (read-only)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--preview", type=Path, metavar="DIR")
    ap.add_argument("--check-mapping", action="store_true")
    a = ap.parse_args(argv)

    if not a.source.expanduser().is_file():
        print(f"source not found: {a.source}", file=sys.stderr)
        return 2
    try:
        spec = load_spec(a.spec)
        out = a.out or (REPO / spec.output)
        build_template(spec, a.source.expanduser(), out)
    except SpecError as e:
        print(f"spec error: {e}", file=sys.stderr)
        return 2

    texts = sum(w.kind == "text" for w in spec.widgets)
    print(f"wrote {out}  ({texts} text + {len(spec.widgets) - texts} checkbox widgets)")
    rc = 0
    missing = missing_widgets(spec, out)
    if missing:
        print(f"ERROR widgets not round-tripped: {missing}", file=sys.stderr)
        rc = 1

    if a.check_mapping:
        from bewerbungsmappe.selbstauskunft import Mapping

        mp = REPO / "templates" / "selbstauskunft" / f"{spec.form}.mapping.yaml"
        if not mp.is_file():
            print(f"no mapping yet: {mp.relative_to(REPO)} (write it next)")
        else:
            mapped = {f.name for f in Mapping.load(mp).fields}
            built = set(spec.names)
            if mapped - built:
                print(f"ERROR mapped but no widget: {sorted(mapped - built)}", file=sys.stderr)
                rc = 1
            if built - mapped:
                print(f"note: widgets not in mapping (stay blank): {sorted(built - mapped)}")
            if not (mapped ^ built):
                print("mapping and widgets match")

    if a.preview:
        for p in render_preview(out, a.preview):
            print(f"preview {p}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
