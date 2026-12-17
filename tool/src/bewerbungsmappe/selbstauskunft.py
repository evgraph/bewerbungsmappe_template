"""Deterministic Selbstauskunft filling from a reviewed field mapping.

The mapping (tool/templates/selbstauskunft/ or docs/forms/*.mapping.yaml) is authoritative. For
each field we resolve an explicit source value, apply an explicit formatter,
and write it into the AcroForm. Nothing is inferred; an unresolved value is
left blank (never coerced to "Nein"/0/"").

`inspect_template` compares a real template's AcroForm fields against the
mapping and reports drift so stale mappings are never used silently.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    NameObject,
    TextStringObject,
)


def _field_name(obj: Any) -> str | None:
    """The field name for a widget annotation.

    A widget may carry its /T directly (field and widget merged, as in the
    ImmoScout24 template) or inherit it from a /Parent field object (as in
    PyMuPDF-generated forms like the Nudelmann template). Walk up /Parent so
    both shapes resolve to the same name. Returns None if neither carries one.
    """
    seen: set[int] = set()
    cur = obj
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        t = cur.get("/T")
        if t is not None:
            return str(t)
        parent = cur.get("/Parent")
        cur = parent.get_object() if parent is not None else None
    return None


def _owning_field(obj: Any) -> Any:
    """The object that owns the field name (/T) for a widget — itself if
    merged, else the nearest /Parent that carries /T. Falls back to the widget
    if no /T is found anywhere (should not happen for a named widget)."""
    cur = obj
    seen: set[int] = set()
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if "/T" in cur:
            return cur
        parent = cur.get("/Parent")
        cur = parent.get_object() if parent is not None else None
    return obj


def _is_button(obj: Any) -> bool:
    """True if this field/widget is a pushbutton/checkbox/radio (/FT == /Btn)."""
    return obj.get("/FT") == NameObject("/Btn")


def _checkbox_on_state(widget: Any) -> NameObject:
    """The 'on' appearance-state name of a checkbox widget (e.g. /Yes). Reads
    it from the widget's /AP /N dictionary, which lists the on-state and /Off.
    Falls back to /Yes (PyMuPDF's default) when the appearance is absent."""
    ap = widget.get("/AP")
    if ap is not None:
        n = ap.get_object().get("/N")
        if n is not None:
            for key in n.get_object().keys():
                if key != "/Off":
                    return NameObject(key)
    return NameObject("/Yes")


def _widget_names_from_reader(reader: PdfReader) -> list[str]:
    """All fillable text-widget names as they appear on the page annotations.

    This is the authoritative set for filling. We use it instead of
    PdfReader.get_fields() because some real templates (e.g. the ImmoScout24
    Selbstauskunft) carry a corrupted /AcroForm /Fields array that omits valid
    widgets; the page annotations still carry every field, so we read those.
    """
    names: list[str] = []
    seen: set[str] = set()
    for page in reader.pages:
        for annot in page.get("/Annots") or []:
            name = _field_name(annot.get_object())
            if name is None or name in seen:
                continue
            seen.add(name)
            names.append(name)
    return names


# --------------------------------------------------------------------------
# Formatters — each turns a raw profile/apartment value into form text.
# A None input always yields None (blank). Formatters never fabricate.
# --------------------------------------------------------------------------


def _fmt_text(v: Any) -> str | None:
    if v is None:
        return None
    return str(v).strip()


def _fmt_date_de(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    return str(v).strip()  # already a string in the config


def _fmt_euro(v: Any) -> str | None:
    """German-style euro with thousands sep and trailing €, e.g. 5.937 €."""
    s = _fmt_euro_plain(v)
    return None if s is None else f"{s} €"


def _fmt_euro_plain(v: Any) -> str | None:
    if v is None:
        return None
    try:
        num = float(v)
    except (TypeError, ValueError):
        return str(v).strip()
    if num == int(num):
        body = f"{int(num):,}".replace(",", ".")
    else:
        body = f"{num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return body


def _fmt_integer(v: Any) -> str | None:
    if v is None:
        return None
    try:
        return str(int(v))
    except (TypeError, ValueError):
        return str(v).strip()


def _fmt_check_nein(v: Any) -> str | None:
    """Mark the "nein" box with X when the declaration is explicitly False.
    True or None (unanswered) leave this box blank — a yes/no question is never
    auto-answered, and an unset value stays blank in BOTH boxes."""
    if v is False:
        return "X"
    return None


def _fmt_check_ja(v: Any) -> str | None:
    """Mark the "ja" box with X when the declaration is explicitly True."""
    if v is True:
        return "X"
    return None


def _fmt_check_set(v: Any) -> str | None:
    """Mark a box when the source carries a real value (non-empty text, a
    number, or True). None, False and "" leave it blank — never inferred."""
    if v is None or v is False:
        return None
    if isinstance(v, str) and not v.strip():
        return None
    return "X"


def _fmt_name_first(v: Any) -> str | None:
    """Profile names are stored "Nachname Vorname". Forms that ask for
    "Vorname, Name" get the two tokens swapped. Anything other than exactly
    two tokens is passed through unchanged (no guessing at name structure)."""
    if v is None:
        return None
    parts = str(v).split()
    if len(parts) == 2:
        return f"{parts[1]} {parts[0]}"
    return str(v).strip()


def _split_addr(v: Any) -> tuple[str, str] | None:
    """Split "Straße Nr, PLZ Ort" at the first comma. None if not splittable."""
    if v is None:
        return None
    s = str(v).strip()
    if "," not in s:
        return None
    street, _, rest = s.partition(",")
    return street.strip(), rest.strip()


def _fmt_addr_street(v: Any) -> str | None:
    parts = _split_addr(v)
    if parts is None:
        return None if v is None else str(v).strip()
    return parts[0]


def _fmt_addr_plzort(v: Any) -> str | None:
    parts = _split_addr(v)
    return None if parts is None else parts[1]


def _fmt_check_adult(v: Any) -> str | None:
    """Mark when a birth date makes the person 18+ today. Computed, never
    guessed: no date (or an unparseable one) leaves the box blank."""
    if not isinstance(v, date):
        return None
    today = date.today()
    age = today.year - v.year - ((today.month, today.day) < (v.month, v.day))
    return "X" if age >= 18 else None


FORMATTERS = {
    "text": _fmt_text,
    "check_adult": _fmt_check_adult,
    "check_set": _fmt_check_set,
    "name_first": _fmt_name_first,
    "addr_street": _fmt_addr_street,
    "addr_plzort": _fmt_addr_plzort,
    "date_de": _fmt_date_de,
    "euro": _fmt_euro,
    "euro_plain": _fmt_euro_plain,
    "integer": _fmt_integer,
    "check_nein": _fmt_check_nein,
    "check_ja": _fmt_check_ja,
}


# --------------------------------------------------------------------------
# Mapping model
# --------------------------------------------------------------------------


@dataclass
class FieldSpec:
    name: str
    label: str
    page: int
    tenant: str
    source: str | None
    format: str
    required: bool = False
    review: bool = False
    # Only for format "check_equals": the box is marked when the source value
    # equals this (case-insensitive), e.g. familienstand == "verheiratet".
    equals: str | None = None


@dataclass
class Mapping:
    template_id: str
    version: str
    expected_field_count: int
    fields: list[FieldSpec]
    source_filename_hint: str | None = None

    @classmethod
    def load(cls, path: str | Path) -> Mapping:
        data = yaml.safe_load(Path(path).read_text())
        t = data["template"]
        fields = [FieldSpec(**{**f, "format": f.get("format", "text")}) for f in data["fields"]]
        return cls(
            template_id=t["id"],
            version=t["version"],
            expected_field_count=t.get("expected_field_count", len(fields)),
            source_filename_hint=t.get("source_filename_hint"),
            fields=fields,
        )


# --------------------------------------------------------------------------
# Source resolution
# --------------------------------------------------------------------------


def _dig(root: Any, dotted: str) -> Any:
    """Resolve a dotted path across dicts, pydantic models, and list indices.
    Returns None if any segment is missing (never raises)."""
    cur = root
    for part in dotted.split("."):
        if cur is None:
            return None
        if part.isdigit() and isinstance(cur, list):
            idx = int(part)
            cur = cur[idx] if idx < len(cur) else None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            cur = getattr(cur, part, None)
    return cur


@dataclass
class FillResult:
    values: dict[str, str]                  # field name -> text written
    missing_required: list[FieldSpec] = field(default_factory=list)
    review_items: list[tuple[str, str]] = field(default_factory=list)  # (label, value)
    blanks: list[str] = field(default_factory=list)  # field names left blank


def resolve_values(mapping: Mapping, sources: dict[str, Any]) -> FillResult:
    """Resolve every mapped field to a formatted string (or blank).

    `sources` maps the root name used in `source` paths ("profile",
    "apartment") to the corresponding object.
    """
    result = FillResult(values={})
    for spec in mapping.fields:
        raw = None
        if spec.source:
            root_name, _, rest = spec.source.partition(".")
            raw = _dig(sources.get(root_name), rest) if rest else sources.get(root_name)
        if spec.format == "check_equals":
            hit = (
                raw is not None
                and spec.equals is not None
                and str(raw).strip().lower() == spec.equals.strip().lower()
            )
            text = "X" if hit else None
        else:
            fmt = FORMATTERS.get(spec.format, _fmt_text)
            text = fmt(raw)
        if text is None or text == "":
            result.blanks.append(spec.name)
            if spec.required:
                result.missing_required.append(spec)
            continue
        result.values[spec.name] = text
        if spec.review:
            result.review_items.append((spec.label, text))
    return result


# --------------------------------------------------------------------------
# Template inspection (drift detection)
# --------------------------------------------------------------------------


@dataclass
class TemplateInspection:
    pages: int
    field_names: list[str]
    mapped_not_in_template: list[str]
    template_not_in_mapping: list[str]
    count_matches: bool

    @property
    def has_drift(self) -> bool:
        return bool(self.mapped_not_in_template or self.template_not_in_mapping)


def inspect_template(template_pdf: str | Path, mapping: Mapping | None = None) -> TemplateInspection:
    reader = PdfReader(str(template_pdf))
    names = _widget_names_from_reader(reader)
    mapped = {f.name for f in mapping.fields} if mapping else set()
    tmpl = set(names)
    return TemplateInspection(
        pages=len(reader.pages),
        field_names=names,
        mapped_not_in_template=sorted(mapped - tmpl) if mapping else [],
        template_not_in_mapping=sorted(tmpl - mapped) if mapping else [],
        count_matches=(len(names) == mapping.expected_field_count) if mapping else True,
    )


# --------------------------------------------------------------------------
# Filling
# --------------------------------------------------------------------------


def fill_selbstauskunft(
    template_pdf: str | Path,
    mapping: Mapping,
    sources: dict[str, Any],
    out_pdf: str | Path,
) -> FillResult:
    """Fill the blank form and write a flattened-value PDF to out_pdf.

    Raises ValueError if a required field is missing — the caller (validation)
    is expected to have checked first, but we fail safe rather than emit an
    incomplete legal document.
    """
    result = resolve_values(mapping, sources)
    if result.missing_required:
        names = ", ".join(s.label for s in result.missing_required)
        raise ValueError(f"Selbstauskunft missing required fields: {names}")

    # Clone preserves the AcroForm; we then write values directly onto the page
    # widgets (robust against a corrupted /Fields array) and rebuild /Fields so
    # the output form is well-formed and viewers re-render the values.
    writer = PdfWriter(clone_from=str(template_pdf))

    all_field_refs: list[Any] = []
    seen_field_ids: set[int] = set()
    for page in writer.pages:
        for annot in page.get("/Annots") or []:
            obj = annot.get_object()
            name = _field_name(obj)
            if name is None:
                continue
            target = obj if "/T" in obj else _owning_field(obj)
            if _is_button(obj) or _is_button(target):
                # Checkbox: toggle the on/off state. Its baked /AP appearance is
                # rendered verbatim by every viewer (NeedAppearances does not
                # regenerate button appearances), so a resolved value marks it
                # on and anything else leaves it off. Keep /AP intact.
                on = _checkbox_on_state(obj)
                state = on if name in result.values else NameObject("/Off")
                target[NameObject("/V")] = state
                obj[NameObject("/AS")] = state
            else:
                # Text field: drop any stale baked appearance so the new value
                # shows (the appearance lives on the widget, not the parent),
                # then write /V onto the object that owns /T.
                if "/AP" in obj:
                    del obj[NameObject("/AP")]
                if name in result.values:
                    target[NameObject("/V")] = TextStringObject(result.values[name])
                elif target.get("/FT") == NameObject("/Tx") or obj.get("/FT") == NameObject("/Tx"):
                    target[NameObject("/V")] = TextStringObject("")
            # /Fields must list top-level field objects, de-duplicated (a split
            # field has one parent shared by one widget here, but guard anyway).
            if id(target) not in seen_field_ids:
                seen_field_ids.add(id(target))
                all_field_refs.append(annot if target is obj else obj.raw_get("/Parent"))

    # Rebuild the AcroForm /Fields array and force appearance regeneration for
    # text fields (button appearances are baked and unaffected by this flag).
    acro = writer._root_object.get("/AcroForm")
    if acro is not None:
        acro = acro.get_object()
        acro[NameObject("/Fields")] = ArrayObject(all_field_refs)
        acro[NameObject("/NeedAppearances")] = BooleanObject(True)

    out = Path(out_pdf)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as fh:
        writer.write(fh)
    return result
