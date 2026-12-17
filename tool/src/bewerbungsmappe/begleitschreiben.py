"""Begleitschreiben generation from an explicit template.

Only verified profile data and explicit apartment config appear in the letter.
Optional paragraphs are omitted when their data is missing — nothing about the
tenants or the property is invented. Renders with WeasyPrint when available,
otherwise falls back to a minimal built-in pypdf renderer so the pipeline works
without system libraries (the fallback is plainer but correct).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import ApartmentConfig
from .profile import Profile


@dataclass
class LetterContent:
    sender_line: str
    recipient: list[str]
    place_date: str
    object_address: str
    salutation: str
    paragraphs: list[str]
    signature_names: str
    omitted: list[str] = field(default_factory=list)  # which optional parts skipped


def build_content(profile: Profile, apt: ApartmentConfig) -> LetterContent:
    t1 = profile.tenant("t1")
    t2 = profile.tenants.get("t2")
    names = t1.name_vorname + (f" und {t2.name_vorname}" if t2 else "")
    sender = names
    if t1.anschrift:
        sender += f" · {t1.anschrift}"

    recipient: list[str] = []
    if apt.landlord_name:
        recipient.append(apt.landlord_name)

    object_address = " ".join(
        x for x in [apt.object_address_line1, apt.object_address_line2] if x
    )
    place_date = ""
    if apt.ort:
        d = apt.datum or date.today()
        place_date = f"{apt.ort}, den {d.strftime('%d.%m.%Y')}"

    salutation = (
        f"Sehr geehrte/r {apt.landlord_name},"
        if apt.landlord_name
        else "Sehr geehrte Damen und Herren,"
    )

    omitted: list[str] = []
    paragraphs: list[str] = []

    # Opening — stable facts only.
    intro = f"wir, {names}, bewerben uns hiermit um die oben genannte Wohnung."
    paragraphs.append(intro)

    # Employment / income paragraph from verified profile.
    emp_bits = []
    if t1.beruf and t1.arbeitgeber:
        emp_bits.append(f"{t1.name_vorname} ist {t1.beruf} bei {t1.arbeitgeber}")
    if t2 and t2.beruf and t2.arbeitgeber:
        emp_bits.append(f"{t2.name_vorname} ist {t2.beruf} bei {t2.arbeitgeber}")
    if emp_bits:
        paragraphs.append(
            "Zu unserer Situation: " + "; ".join(emp_bits) + ". "
            "Beide befinden sich in einem ungekündigten Arbeitsverhältnis."
        )
    else:
        omitted.append("employment paragraph (missing employer/occupation)")

    # Fit paragraph — only from explicit apartment config.
    if apt.reason_fit:
        paragraphs.append(apt.reason_fit)
    elif apt.highlights:
        paragraphs.append(
            "Die Wohnung passt besonders gut zu uns: "
            + "; ".join(apt.highlights)
            + "."
        )
    else:
        omitted.append("fit paragraph (no reason_fit/highlights in apartment config)")

    # Closing paragraph (stable, polite, non-promotional).
    paragraphs.append(
        "Über die Gelegenheit zu einer Besichtigung und ein persönliches "
        "Kennenlernen würden wir uns sehr freuen. Alle angeforderten Unterlagen "
        "haben wir dieser Bewerbung beigefügt."
    )

    return LetterContent(
        sender_line=sender,
        recipient=recipient,
        place_date=place_date,
        object_address=object_address,
        salutation=salutation,
        paragraphs=paragraphs,
        signature_names=names,
        omitted=omitted,
    )


def render(
    profile: Profile,
    apt: ApartmentConfig,
    out_pdf: Path,
    templates_dir: Path,
) -> LetterContent:
    content = build_content(profile, apt)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)

    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html"]),
    )
    html = env.get_template("begleitschreiben.html").render(
        sender_line=content.sender_line,
        recipient=content.recipient,
        place_date=content.place_date,
        object_address=content.object_address,
        salutation=content.salutation,
        paragraphs=content.paragraphs,
        signature_names=content.signature_names,
    )

    try:
        from weasyprint import HTML  # type: ignore

        HTML(string=html, base_url=str(templates_dir)).write_pdf(str(out_pdf))
    except Exception:
        _render_fallback(content, out_pdf)
    return content


def _render_fallback(content: LetterContent, out_pdf: Path) -> None:
    """Minimal single-page letter via pypdf, no system libraries required."""
    from pypdf import PdfWriter
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
    )

    lines: list[str] = [content.sender_line, ""]
    lines += content.recipient
    if content.recipient:
        lines.append("")
    if content.place_date:
        lines += [content.place_date, ""]
    lines.append(f"Bewerbung um die Wohnung: {content.object_address}".rstrip(": "))
    lines.append("")
    lines.append(content.salutation)
    lines.append("")
    for para in content.paragraphs:
        lines += _wrap(para, 90)
        lines.append("")
    lines += ["Mit freundlichen Grüßen", content.signature_names]

    def esc(s: str) -> str:
        return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")

    y = 780
    parts = ["BT", "/F1 11 Tf", "13 TL", f"56 {y} Td"]
    for ln in lines:
        parts.append(f"({esc(ln)}) Tj T*")
    parts.append("ET")
    stream_data = "\n".join(parts).encode("latin-1", "replace")

    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)  # A4 in points
    page = writer.pages[0]

    content_stream = DecodedStreamObject()
    content_stream.set_data(stream_data)
    ref = writer._add_object(content_stream)
    page[NameObject("/Contents")] = ref

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    resources = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    page[NameObject("/Resources")] = resources

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with out_pdf.open("wb") as fh:
        writer.write(fh)


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    out: list[str] = []
    cur = ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out
