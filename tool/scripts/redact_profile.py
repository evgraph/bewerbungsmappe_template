#!/usr/bin/env python3
"""Build redacted copies of your documents and verify them.

    python tool/scripts/redact_profile.py                    # my/documents/_originals -> my/documents
    python tool/scripts/redact_profile.py <originals> <out>  [--config FILE]
    python tool/scripts/redact_profile.py --verify-only [<dir>] [--config FILE]

Defaults follow the data-root layout (see tool/src/bewerbungsmappe/paths.py):
originals in my/documents/_originals/, redacted copies in my/documents/,
config my/documents/redaction.yaml (start from tool/examples/redaction.example.yaml).
Scan box positions are found with tool/scripts/measure_form.py --png.

After writing, the output is always re-checked (IBAN / Steuer-ID / SV-Nr.
still readable, scans not fully flattened). Exit 1 if anything is found.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bewerbungsmappe.config import ConfigError, resolve_data_root
from bewerbungsmappe.paths import ORIGINALS, documents_dir, originals_dir
from bewerbungsmappe.profile_redaction import (
    RedactionConfig,
    RedactionConfigError,
    leaks,
    redact_tree,
    verify_tree,
)


def _default_config(docs: Path, src: Path) -> Path:
    for cand in (docs / "redaction.yaml", src / "redaction.yaml"):
        if cand.is_file():
            return cand
    return docs / "redaction.yaml"   # not found -> clear error from load()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dirs", nargs="*", type=Path)
    ap.add_argument("--config", type=Path)
    ap.add_argument("--data-root", type=Path)
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args(argv)

    try:
        if len(a.dirs) in (0, 1) and not (a.verify_only and a.dirs):
            root = resolve_data_root(a.data_root)
            docs, src = documents_dir(root), originals_dir(root)
        if a.verify_only:
            if len(a.dirs) > 1:
                ap.error("--verify-only takes at most one folder")
            out = a.dirs[0] if a.dirs else docs
            cfg_path = a.config or (_default_config(docs, src) if not a.dirs else None)
            cfg = RedactionConfig.load(cfg_path) if cfg_path and cfg_path.is_file() else None
        else:
            if len(a.dirs) == 2:
                src, out = a.dirs
                cfg = RedactionConfig.load(a.config or src / "redaction.yaml")
            elif not a.dirs:
                out = docs
                if not src.is_dir():
                    print(f"error: no originals folder {src} — put your documents in "
                          f"documents/{ORIGINALS}/<category>/ first", file=sys.stderr)
                    return 2
                cfg = RedactionConfig.load(a.config or _default_config(docs, src))
            else:
                ap.error("give both <originals> <out>, or neither")
            print("\n".join(redact_tree(src, out, cfg)))
    except (RedactionConfigError, ConfigError) as e:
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
