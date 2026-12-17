#!/usr/bin/env python3
"""Build redacted copies of the profile documents and verify them.

    python scripts/redact_profile.py <originals_dir> <out_dir> [--config FILE]
    python scripts/redact_profile.py --verify-only <out_dir> [--config FILE]

Typical layout: originals in <data_root>/profile/_originals/, redacted copies
in <data_root>/profile/. The redaction config defaults to
<originals_dir>/redaction.yaml (start from config/redaction.example.yaml).
Scan box positions are found with scripts/measure_form.py --png.

After writing, the output is always re-checked (IBAN / Steuer-ID / SV-Nr.
still readable, scans not fully flattened). Exit 1 if anything is found.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bewerbungsmappe.profile_redaction import (
    RedactionConfig,
    RedactionConfigError,
    leaks,
    redact_tree,
    verify_tree,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dirs", nargs="+", type=Path)
    ap.add_argument("--config", type=Path)
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args(argv)

    try:
        if a.verify_only:
            if len(a.dirs) != 1:
                ap.error("--verify-only takes exactly one folder")
            out = a.dirs[0]
            cfg = RedactionConfig.load(a.config) if a.config else None
        else:
            if len(a.dirs) != 2:
                ap.error("need <originals_dir> <out_dir>")
            src, out = a.dirs
            cfg = RedactionConfig.load(a.config or src / "redaction.yaml")
            print("\n".join(redact_tree(src, out, cfg)))
    except RedactionConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    findings = verify_tree(out, cfg)
    for f in findings:
        if f.startswith("note "):
            print(f"  {f}")
    if leaks(findings):
        print("\nVERIFY: possible leaks —", file=sys.stderr)
        for f in leaks(findings):
            print(f"  {f}", file=sys.stderr)
        return 1
    print("\nVERIFY: clean (no full IBAN / Steuer-ID / SV-Nr. readable; scans flattened)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
