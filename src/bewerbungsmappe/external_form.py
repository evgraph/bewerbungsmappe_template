"""Landlord forms that are ALREADY fillable (Heimstaden, BUWOG, …).

Two steps, both deterministic:

1. ``describe_fields(pdf)`` lists every widget with its type, page, position,
   a best-effort label taken from the printed text next to it, and whether it
   already holds a value (never the value itself). ``skeleton_mapping`` turns
   that into a starting ``*.mapping.yaml`` with ``source: null`` everywhere —
   a human then points each field at a profile/apartment path.
2. Filling reuses ``selbstauskunft.fill_selbstauskunft`` with that mapping, so
   the same rules hold: explicit sources only, unknowns stay blank, ``review``
   fields are surfaced.

Radio-button groups are reported but not filled (the filler handles text
fields and independent checkboxes only) — tick those by hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class FormField:
    name: str
    kind: str            # text | checkbox | radio | choice | signature | other
    page: int            # 0-based
    rect: tuple[float, float, float, float]
    label: str
    has_value: bool
    on_state: str | None = None


def _label_for(words: list[tuple], rect) -> str:
    """Printed text to the left on the same line, else the line just above."""
    y_mid = (rect[1] + rect[3]) / 2
    left = [w for w in words if w[2] <= rect[0] + 2 and w[1] - 2 <= y_mid <= w[3] + 2]
    if left:
        left.sort(key=lambda w: w[0])
        # keep the run of words closest to the field
        run, last_x = [], None
        for w in reversed(left):
            if last_x is not None and last_x - w[2] > 12:
                break
            run.insert(0, w[4])
            last_x = w[0]
        return " ".join(run)[-80:]
    above = [w for w in words if 0 < rect[1] - w[3] < 18 and w[2] > rect[0] - 5 and w[0] < rect[2]]
    if above:
        above.sort(key=lambda w: (w[1], w[0]))
        return " ".join(w[4] for w in above)[:80]
    return ""


def describe_fields(pdf: str | Path) -> list[FormField]:
    import pymupdf

    kinds = {
        pymupdf.PDF_WIDGET_TYPE_TEXT: "text",
        pymupdf.PDF_WIDGET_TYPE_CHECKBOX: "checkbox",
        pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON: "radio",
        pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "choice",
        pymupdf.PDF_WIDGET_TYPE_LISTBOX: "choice",
        pymupdf.PDF_WIDGET_TYPE_SIGNATURE: "signature",
    }
    out: list[FormField] = []
    seen: set[str] = set()
    with pymupdf.open(str(pdf)) as doc:
        for pno, page in enumerate(doc):
            words = page.get_text("words")
            for w in page.widgets() or []:
                kind = kinds.get(w.field_type, "other")
                key = f"{w.field_name}" if kind != "radio" else f"{w.field_name}#{pno}#{w.rect}"
                if key in seen:
                    continue
                seen.add(key)
                v = w.field_value
                has = bool(v) and v not in ("Off", False, "")
                out.append(
                    FormField(
                        name=w.field_name,
                        kind=kind,
                        page=pno,
                        rect=tuple(round(c, 1) for c in w.rect),
                        label=_label_for(words, w.rect),
                        has_value=has,
                        on_state=str(w.on_state()) if kind in ("checkbox", "radio") else None,
                    )
                )
    return out


def skeleton_mapping(fields: list[FormField], template_id: str, version: str = "v1",
                     source_hint: str | None = None) -> str:
    """A starting mapping: every fillable field, source null (= stays blank)."""
    fillable = [f for f in fields if f.kind in ("text", "checkbox", "choice")]
    q = lambda s: "'" + s.replace("'", "''") + "'"
    lines = [
        "# " + "=" * 74,
        f"# Field mapping — landlord's own fillable form '{template_id}' (generated skeleton).",
        "# Fill in `source:` (profile.tenants.t1.…, profile.household.…, apartment.…)",
        "# and `format:` per field. `source: null` stays BLANK — that is fine for",
        "# anything not known. Mark legally sensitive answers `review: true`.",
        "# Formats: text, date_de, euro, euro_plain, integer, name_first, addr_street,",
        "# addr_plzort, check_set, check_ja, check_nein, check_equals (+ equals:), check_adult.",
    ]
    radios = sorted({f.name for f in fields if f.kind == "radio"})
    if radios:
        lines.append(f"# Radio groups (NOT filled — tick by hand): {', '.join(radios)}")
    lines += ["# " + "=" * 74, "", "template:", f"  id: {template_id}", f"  version: {version}"]
    if source_hint:
        lines.append(f"  source_filename_hint: {q(source_hint)}")
    lines += [f"  expected_field_count: {len({f.name for f in fields})}", "", "fields:"]
    for f in fillable:
        fmt = "check_set" if f.kind == "checkbox" else "text"
        lines += [
            f"  - name: {q(f.name)}",
            f"    label: {q(f.label or f.name)}",
            f"    page: {f.page + 1}",
            "    tenant: household",
            "    source: null",
            f"    format: {fmt}",
            "    required: false",
            "    review: false",
        ]
    return "\n".join(lines) + "\n"
