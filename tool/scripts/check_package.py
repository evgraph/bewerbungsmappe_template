#!/usr/bin/env python3
"""Final check of a Bewerbungsmappe PDF before sending.

    python tool/scripts/check_package.py <package.pdf> [--profile profile.yaml]
                                                  [--pages N] [--png DIR]

Errors (exit 1): readable full IBAN / Steuer-ID / SV-Nr., unreadable PDF.
Warnings: ID number readable outside a form, duplicate pages, large file,
page count ≠ --pages. Notes: image-only pages, empty form fields.
--png renders contact sheets (12 pages each) for a visual pass.
Nothing is printed from the documents themselves — only page numbers.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bewerbungsmappe.package_check import check_package, contact_sheet


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--profile", type=Path,
                    help="profile.yaml for the ID-number check (default: docs/profile.yaml if present)")
    ap.add_argument("--pages", type=int, help="expected page count")
    ap.add_argument("--png", type=Path, metavar="DIR")
    a = ap.parse_args(argv)
    if not a.pdf.is_file():
        print(f"not found: {a.pdf}", file=sys.stderr)
        return 2
    profile = None
    if a.profile is None:
        from bewerbungsmappe.paths import DEFAULT_DATA_ROOT, profile_path

        if profile_path(DEFAULT_DATA_ROOT).is_file():
            a.profile = profile_path(DEFAULT_DATA_ROOT)
    if a.profile:
        from bewerbungsmappe.profile import load_profile

        profile = load_profile(a.profile)

    rep = check_package(a.pdf, profile, a.pages)
    print(f"{a.pdf.name}: {rep.pages} pages, {rep.size_mb:.1f} MB")
    for e in rep.errors:
        print(f"ERROR   {e}")
    for w in rep.warnings:
        print(f"WARNING {w}")
    for n in rep.notes:
        print(f"note    {n}")
    if a.png:
        for p in contact_sheet(a.pdf, a.png):
            print(f"sheet   {p}")
    print("OK" if rep.ok else "NOT OK — fix before sending")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
