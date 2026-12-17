"""Last look at a finished Bewerbungsmappe before it is sent.

Checks a generated (or hand-assembled) package PDF for things that should not
leave the house and for assembly slips:

errors (exit 1)
  * a full IBAN (outside a page footer), a Steuer-ID-like or an SV-Nr.-like
    number is readable in the text layer,
  * the PDF does not open / has no pages.
warnings
  * a full IBAN in a page footer (usually the landlord's own on their form),
  * a tenant's ID-document number (from profile.yaml) is readable — expected
    only inside a Selbstauskunft that asks for it,
  * two pages are pixel-identical (a document included twice),
  * the file is large for e-mail / portal uploads,
  * the page count differs from what the caller expected.
notes
  * image-only pages (scans — the text checks cannot see into them; look at
    the contact sheet), empty form fields.

Findings name the page, never the value.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .profile_redaction import FOOTER_FRACTION, STEUER_ID, SVNR
from .redact import find_iban_spans

LARGE_MB = 15.0


@dataclass
class PackageReport:
    path: Path
    pages: int = 0
    size_mb: float = 0.0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _id_numbers(profile: Any) -> dict[str, str]:
    out = {}
    tenants = getattr(profile, "tenants", None) or {}
    for key, t in tenants.items():
        num = getattr(t, "ausweisnummer", None)
        if num and len(str(num).strip()) >= 6:
            out[key] = str(num).replace(" ", "")
    return out


def check_package(
    pdf: str | Path, profile: Any | None = None, expected_pages: int | None = None
) -> PackageReport:
    import pymupdf

    rep = PackageReport(path=Path(pdf))
    try:
        rep.size_mb = rep.path.stat().st_size / 1_048_576
        doc = pymupdf.open(str(pdf))
    except Exception as e:
        rep.errors.append(f"cannot open: {type(e).__name__}")
        return rep
    rep.pages = doc.page_count
    if rep.pages == 0:
        rep.errors.append("PDF has no pages")
        return rep
    if expected_pages is not None and expected_pages != rep.pages:
        rep.warnings.append(f"{rep.pages} pages, expected {expected_pages}")
    if rep.size_mb > LARGE_MB:
        rep.warnings.append(
            f"{rep.size_mb:.1f} MB — many mail servers/portals cap uploads around 10–20 MB"
        )

    ids = _id_numbers(profile) if profile is not None else {}
    image_only, hashes = [], {}
    empty_fields = 0
    for i, page in enumerate(doc, 1):
        text = page.get_text()
        if not text.strip():
            image_only.append(i)
        for rect, _iban in find_iban_spans(page):
            if rect.y0 > FOOTER_FRACTION * page.rect.height:
                # printed in a page footer: almost always the landlord's / agency's
                # own bank details on their form, not the applicants'
                rep.warnings.append(f"p{i}: full IBAN in the page footer (landlord's own?)")
            else:
                rep.errors.append(f"p{i}: full IBAN readable")
        toks = [w[4].strip(":;,.") for w in page.get_text("words")]
        if any(SVNR.match(t) for t in toks):
            rep.errors.append(f"p{i}: SV-Nr.-like number readable")
        if any(STEUER_ID.match(t) for t in toks):
            rep.errors.append(f"p{i}: Steuer-ID-like number readable")
        compact = text.replace(" ", "")
        for key, num in ids.items():
            if num in compact:
                rep.warnings.append(f"p{i}: {key} ID-document number readable "
                                    "(fine only inside a Selbstauskunft that asks for it)")
        for w in page.widgets() or []:
            if w.field_type == pymupdf.PDF_WIDGET_TYPE_TEXT and not (w.field_value or "").strip():
                empty_fields += 1
        h = hashlib.md5(page.get_pixmap(dpi=20).samples).hexdigest()
        if h in hashes:
            rep.warnings.append(f"p{i} looks identical to p{hashes[h]} (document included twice?)")
        else:
            hashes[h] = i
    doc.close()
    if image_only:
        rep.notes.append(
            f"image-only pages (text checks can't see into them — inspect visually): "
            f"{_ranges(image_only)}"
        )
    if empty_fields:
        rep.notes.append(f"{empty_fields} empty text form field(s) — fine if intentionally blank")
    return rep


def _ranges(nums: list[int]) -> str:
    out, start, prev = [], None, None
    for n in nums + [None]:  # type: ignore[list-item]
        if start is None:
            start = prev = n
        elif n is not None and n == prev + 1:
            prev = n
        else:
            out.append(f"{start}" if start == prev else f"{start}–{prev}")
            start = prev = n
    return ", ".join(out)


def contact_sheet(pdf: str | Path, out_dir: str | Path, per_sheet: int = 12,
                  cols: int = 4, thumb_w: int = 300) -> list[Path]:
    """Render page thumbnails into labelled grid PNGs for a quick visual pass."""
    import pymupdf

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf))
    paths = []
    for s in range(0, doc.page_count, per_sheet):
        chunk = list(range(s, min(s + per_sheet, doc.page_count)))
        rows = (len(chunk) + cols - 1) // cols
        thumb_h = int(thumb_w * 1.414)
        sheet = pymupdf.open()
        pw, ph = cols * (thumb_w + 10) + 10, rows * (thumb_h + 24) + 10
        page = sheet.new_page(width=pw, height=ph)
        for k, i in enumerate(chunk):
            src = doc[i]
            zoom = thumb_w / src.rect.width
            pix = src.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
            x = 10 + (k % cols) * (thumb_w + 10)
            y = 10 + (k // cols) * (thumb_h + 24)
            r = pymupdf.Rect(x, y + 14, x + thumb_w, y + 14 + min(thumb_h, pix.height))
            page.insert_image(r, pixmap=pix)
            page.draw_rect(r, color=(0.6, 0.6, 0.6), width=0.5)
            page.insert_text((x, y + 10), f"p{i + 1}", fontsize=10)
        p = out_dir / f"{Path(pdf).stem}_pages_{s + 1}-{chunk[-1] + 1}.png"
        page.get_pixmap(dpi=72).save(str(p))
        sheet.close()
        paths.append(p)
    doc.close()
    return paths
