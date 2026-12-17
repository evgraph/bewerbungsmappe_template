#!/usr/bin/env python3
"""Measure a flat PDF form so widgets can be placed: words, underlines,
table cells and checkbox glyphs with their coordinates.

    python tool/scripts/measure_form.py <form.pdf> [--pages 1,2] [--json OUT]
                                              [--png DIR] [--dpi 110]

Prints, per page (PDF points, top-left origin — the same convention as
docs/forms/*.fields.yaml):

* TEXT LINES  — each printed line with its bbox (find the labels),
* UNDERLINES  — horizontal rules ``x0..x1 @ y`` → use as ``line: [x0, x1, y]``,
* BOXES       — "☐"/"□"/"[ ]" glyphs with their centre → ``center: [cx, cy]``,
* CELLS       — rectangles from the vector grid (table cells) → ``rect:``.

``--png DIR`` renders each page with a labelled 50-pt grid so positions can be
read off by eye; ``--json`` dumps everything for scripting. Read-only.
"""

from __future__ import annotations

import argparse
import json
import sys
from itertools import groupby
from pathlib import Path

import pymupdf

BOX_GLYPHS = {"☐", "□", "❑", "◻", "▢", "☑", "☒"}


def _r(v: float) -> float:
    return round(v, 1)


def measure_page(page: pymupdf.Page) -> dict:
    words = page.get_text("words")
    words.sort(key=lambda w: (w[5], w[6], w[7]))
    lines = []
    boxes = []
    for _k, grp in groupby(words, key=lambda w: (w[5], w[6])):
        g = list(grp)
        lines.append(
            {
                "text": " ".join(w[4] for w in g),
                "bbox": [_r(min(w[0] for w in g)), _r(min(w[1] for w in g)),
                         _r(max(w[2] for w in g)), _r(max(w[3] for w in g))],
            }
        )
        for i, w in enumerate(g):
            t = w[4]
            if t[:1] in BOX_GLYPHS:
                # the glyph may be glued to its label ("☐Hund"): use the
                # first character's share of the word box
                cw = (w[2] - w[0]) / max(len(t), 1)
                boxes.append({"label": t[1:] or (g[i + 1][4] if i + 1 < len(g) else ""),
                              "center": [_r(w[0] + cw / 2), _r((w[1] + w[3]) / 2)]})
            elif t in ("[]", "[ ]") or (t == "[" and i + 1 < len(g) and g[i + 1][4] == "]"):
                pair = t == "["                    # "[" and "]" are separate words
                end = g[i + 1][2] if pair else w[2]
                nxt = i + (2 if pair else 1)
                boxes.append({"label": g[nxt][4] if nxt < len(g) else "",
                              "center": [_r((w[0] + end) / 2), _r((w[1] + w[3]) / 2)]})
    lines.sort(key=lambda l: (l["bbox"][1], l["bbox"][0]))

    underlines, cells = [], []
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] == "l":
                p1, p2 = item[1], item[2]
                if abs(p1.y - p2.y) < 0.6 and abs(p1.x - p2.x) > 15:
                    underlines.append([_r(min(p1.x, p2.x)), _r(max(p1.x, p2.x)), _r(p1.y)])
            elif item[0] == "re":
                r = item[1]
                if r.height < 1.2 and r.width > 15:  # thin filled rect = a rule
                    underlines.append([_r(r.x0), _r(r.x1), _r((r.y0 + r.y1) / 2)])
                elif 5 < r.width < 12 and 5 < r.height < 12:  # vector checkbox
                    boxes.append({"label": "(vector)", "center": [_r((r.x0 + r.x1) / 2),
                                                                  _r((r.y0 + r.y1) / 2)]})
                elif r.width > 15 and r.height > 8:
                    cells.append([_r(r.x0), _r(r.y0), _r(r.x1), _r(r.y1)])
    dedup = lambda xs: [list(t) for t in sorted({tuple(x) for x in xs}, key=lambda t: (t[-1] if len(t) == 3 else t[1], t[0]))]
    return {
        "size": [_r(page.rect.width), _r(page.rect.height)],
        "lines": lines,
        "underlines": dedup(underlines),
        "boxes": sorted(boxes, key=lambda b: (b["center"][1], b["center"][0])),
        "cells": dedup(cells),
    }


def render_grid(page: pymupdf.Page, out: Path, dpi: int) -> None:
    w, h = page.rect.width, page.rect.height
    shape = page.new_shape()
    for x in range(0, int(w) + 1, 10):
        shape.draw_line((x, 0), (x, h))
        shape.finish(color=(0.2, 0.4, 1), width=0.6 if x % 50 == 0 else 0.15,
                     stroke_opacity=0.6 if x % 50 == 0 else 0.25)
    for y in range(0, int(h) + 1, 10):
        shape.draw_line((0, y), (w, y))
        shape.finish(color=(0.2, 0.4, 1), width=0.6 if y % 50 == 0 else 0.15,
                     stroke_opacity=0.6 if y % 50 == 0 else 0.25)
    shape.commit()
    for x in range(50, int(w), 50):
        page.insert_text((x + 1, 8), str(x), fontsize=6, color=(0.8, 0, 0))
    for y in range(50, int(h), 50):
        page.insert_text((1, y - 1), str(y), fontsize=6, color=(0.8, 0, 0))
    page.get_pixmap(dpi=dpi).save(str(out))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--pages", help="1-based, comma-separated (default: all)")
    ap.add_argument("--json", type=Path, metavar="OUT")
    ap.add_argument("--png", type=Path, metavar="DIR")
    ap.add_argument("--dpi", type=int, default=110)
    a = ap.parse_args(argv)
    if not a.pdf.is_file():
        print(f"not found: {a.pdf}", file=sys.stderr)
        return 2

    doc = pymupdf.open(str(a.pdf))
    pages = [int(p) - 1 for p in a.pages.split(",")] if a.pages else range(doc.page_count)
    if any(widgets for widgets in (list(doc[i].widgets() or []) for i in pages)):
        print("note: this PDF already has form fields — use tool/scripts/fill_external_form.py "
              "fields <pdf> instead of building a template.\n")
    result = {}
    for i in pages:
        m = measure_page(doc[i])
        result[i + 1] = m
        print(f"=== page {i + 1}  ({m['size'][0]} x {m['size'][1]} pt)")
        print("TEXT LINES")
        for ln in m["lines"]:
            print(f"  {ln['bbox']}  {ln['text']}")
        print("UNDERLINES  [x0, x1, y]")
        for u in m["underlines"]:
            print(f"  {u}")
        print("BOXES  center [cx, cy]")
        for b in m["boxes"]:
            print(f"  {b['center']}  {b['label']}")
        print(f"CELLS  [x0, y0, x1, y1]  ({len(m['cells'])})")
        for c in m["cells"]:
            print(f"  {c}")
        if not m["lines"]:
            print("  (no text layer — scanned form; read positions from --png)")
    if a.json:
        a.json.write_text(json.dumps(result, ensure_ascii=False, indent=1))
        print(f"json -> {a.json}")
    if a.png:
        a.png.mkdir(parents=True, exist_ok=True)
        for i in pages:
            out = a.png / f"{a.pdf.stem}_p{i + 1}_grid.png"
            render_grid(doc[i], out, a.dpi)
            print(f"grid -> {out}")
    doc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
