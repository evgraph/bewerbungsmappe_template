"""Turn a *flat* landlord PDF into a fillable AcroForm template.

Many landlords hand out Selbstauskunft / pet-permission forms as flat PDFs
(text and lines, zero form fields). The deterministic filler
(`selbstauskunft.fill_selbstauskunft`) writes into AcroForm widgets, so a flat
form first needs real widgets stamped at measured coordinates.

Everything form-specific lives in a field spec, ``docs/forms/<id>.fields.yaml``::

    form: murek_v1
    description: MUREK Group "Mietantrag mit Mieterselbstauskunft", Stand 11/2024
    output: murek_v1.pdf        # optional; default <form>.pdf next to this spec
    keep_pages: [0, 1, 2]       # optional — drop "nicht zurücksenden" pages
    default_fontsize: 9         # 0 = auto-fit
    text:
      - {name: obj_strasse, page: 0, line: [70.9, 460.9, 383.0]}
      - {name: t1_name, page: 0, rect: [233.5, 566, 390.5, 582], fontsize: 0}
    checkbox:
      - {name: haustiere_ja, page: 1, center: [349.7, 633.2]}

Geometry (PDF points, top-left origin, as reported by scripts/measure_form.py):

* ``rect: [x0, y0, x1, y1]`` — explicit widget box.
* ``line: [x0, x1, y]`` (+ optional ``h``, default 13) — a text field sitting
  on a printed underline at ``y`` spanning ``x0..x1`` (1.5 pt inset).
* ``center: [cx, cy]`` (+ optional ``size``, default 7.2) — a checkbox centred
  on a printed "☐" / "[ ]" glyph.

Widget names must match the ``name:`` keys of the form's
``docs/forms/<id>.mapping.yaml``.

This is a BUILD-TIME helper (PyMuPDF). The runtime filler stays pure-pypdf.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

LINE_H = 13.0        # default text-field height above an underline
LINE_INSET = 1.5     # horizontal inset from the underline ends
LINE_LIFT = 0.8      # gap between the field bottom and the underline
BOX_SIZE = 7.2       # checkbox edge length


class SpecError(ValueError):
    """Raised for a malformed field spec."""


@dataclass
class WidgetSpec:
    name: str
    page: int
    rect: tuple[float, float, float, float]
    kind: str                       # "text" | "checkbox"
    fontsize: float | None = None   # text only; None -> spec default


@dataclass
class FormSpec:
    form: str
    output: str
    widgets: list[WidgetSpec]
    keep_pages: list[int] | None = None
    default_fontsize: float = 9
    font: str = "Helv"
    description: str = ""
    path: Path | None = field(default=None, repr=False)

    @property
    def output_path(self) -> Path:
        """Where the built template goes: ``output`` relative to the spec file."""
        base = self.path.parent if self.path else Path.cwd()
        return base / self.output

    @property
    def names(self) -> list[str]:
        return [w.name for w in self.widgets]


def _rect(entry: dict[str, Any], kind: str) -> tuple[float, float, float, float]:
    keys = [k for k in ("rect", "line", "center") if k in entry]
    if len(keys) != 1:
        raise SpecError(f"{entry.get('name')}: give exactly one of rect / line / center")
    k = keys[0]
    v = [float(x) for x in entry[k]]
    if k == "rect":
        if len(v) != 4:
            raise SpecError(f"{entry['name']}: rect needs [x0, y0, x1, y1]")
        x0, y0, x1, y1 = v
    elif k == "line":
        if len(v) != 3:
            raise SpecError(f"{entry['name']}: line needs [x0, x1, y]")
        lx0, lx1, ly = v
        h = float(entry.get("h", LINE_H))
        x0, y0, x1, y1 = lx0 + LINE_INSET, ly - h, lx1 - LINE_INSET, ly - LINE_LIFT
    else:
        if len(v) != 2:
            raise SpecError(f"{entry['name']}: center needs [cx, cy]")
        s = float(entry.get("size", BOX_SIZE)) / 2
        x0, y0, x1, y1 = v[0] - s, v[1] - s, v[0] + s, v[1] + s
    if not (x1 > x0 and y1 > y0):
        raise SpecError(f"{entry['name']}: empty rectangle {x0, y0, x1, y1}")
    return (x0, y0, x1, y1)


def load_spec(path: str | Path) -> FormSpec:
    p = Path(path)
    data = yaml.safe_load(p.read_text()) or {}
    if not data.get("form"):
        raise SpecError(f"{p.name}: missing 'form'")
    widgets: list[WidgetSpec] = []
    for kind, key in (("text", "text"), ("checkbox", "checkbox")):
        for e in data.get(key) or []:
            if "name" not in e or "page" not in e:
                raise SpecError(f"{p.name}: every widget needs name + page ({e})")
            widgets.append(
                WidgetSpec(
                    name=str(e["name"]),
                    page=int(e["page"]),
                    rect=_rect(e, kind),
                    kind=kind,
                    fontsize=e.get("fontsize") if kind == "text" else None,
                )
            )
    dupes = sorted({n for n in (w.name for w in widgets) if [w.name for w in widgets].count(n) > 1})
    if dupes:
        raise SpecError(f"{p.name}: duplicate widget names: {', '.join(dupes)}")
    return FormSpec(
        form=str(data["form"]),
        output=str(data.get("output") or f"{data['form']}.pdf"),
        widgets=widgets,
        keep_pages=data.get("keep_pages"),
        default_fontsize=float(data.get("default_fontsize", 9)),
        font=str(data.get("font", "Helv")),
        description=str(data.get("description", "")),
        path=p,
    )


def build_template(spec: FormSpec, source_pdf: str | Path, out_pdf: str | Path) -> Path:
    """Stamp the spec's widgets onto a copy of ``source_pdf``. The source is
    opened read-only; the result is written to ``out_pdf``."""
    import pymupdf

    doc = pymupdf.open(str(source_pdf))
    if spec.keep_pages is not None:
        bad = [i for i in spec.keep_pages if i >= doc.page_count]
        if bad:
            raise SpecError(f"keep_pages {bad} out of range (source has {doc.page_count} pages)")
        doc.select(list(spec.keep_pages))
    for w in spec.widgets:
        if w.page >= doc.page_count:
            raise SpecError(f"{w.name}: page {w.page} out of range ({doc.page_count} pages)")
        wd = pymupdf.Widget()
        wd.field_name = w.name
        wd.rect = pymupdf.Rect(*w.rect)
        wd.fill_color = None
        wd.border_color = None
        wd.border_width = 0
        if w.kind == "text":
            wd.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
            wd.text_font = spec.font
            wd.text_fontsize = spec.default_fontsize if w.fontsize is None else float(w.fontsize)
        else:
            wd.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
            wd.field_value = False
        doc[w.page].add_widget(wd)
    out = Path(out_pdf)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out), garbage=4, deflate=True)
    doc.close()
    return out


def missing_widgets(spec: FormSpec, built_pdf: str | Path) -> list[str]:
    """Names from the spec that the project's own pypdf inspector cannot see in
    the built template (i.e. would not be fillable). Empty list = round-trip OK."""
    from .selbstauskunft import inspect_template

    found = set(inspect_template(built_pdf, None).field_names)
    return [n for n in spec.names if n not in found]


def dump_widgets(pdf: str | Path) -> list[dict[str, Any]]:
    """All widgets of a PDF as plain dicts (name, kind, page, rect, fontsize)."""
    import pymupdf

    out: list[dict[str, Any]] = []
    with pymupdf.open(str(pdf)) as doc:
        for pno, page in enumerate(doc):
            for w in page.widgets() or []:
                is_box = w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX
                out.append(
                    {
                        "name": w.field_name,
                        "kind": "checkbox" if is_box else "text",
                        "page": pno,
                        "rect": tuple(round(c, 3) for c in w.rect),
                        "fontsize": None if is_box else w.text_fontsize,
                    }
                )
    return out


def strip_widgets(pdf: str | Path, out_pdf: str | Path) -> Path:
    """Write a copy of ``pdf`` with every form widget removed (a 'flat' form).
    Used to re-derive or regression-test a template without the original."""
    import pymupdf

    doc = pymupdf.open(str(pdf))
    for page in doc:
        for w in list(page.widgets() or []):
            page.delete_widget(w)
    out = Path(out_pdf)
    doc.save(str(out), garbage=4, deflate=True)
    doc.close()
    return out


def render_preview(pdf: str | Path, out_dir: str | Path, dpi: int = 110) -> list[Path]:
    """Render each page to PNG with every text widget showing its own name and
    every checkbox ticked, so placement can be checked by eye."""
    import pymupdf

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf))
    for page in doc:
        for w in list(page.widgets() or []):
            if w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
                w.field_value = w.on_state()
            else:
                w.field_value = w.field_name
            w.border_color = (1, 0, 0)
            w.border_width = 0.5
            w.update()
    paths = []
    for i, page in enumerate(doc):
        p = out_dir / f"{Path(pdf).stem}_p{i + 1}.png"
        page.get_pixmap(dpi=dpi).save(str(p))
        paths.append(p)
    doc.close()
    return paths
