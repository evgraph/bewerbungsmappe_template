"""Assemble the final package PDF from ordered source files.

Safety properties:
  * original source files are never modified (read-only use),
  * images (ID copies) are converted to PDF pages in a temp area,
  * output is written to a temp file and moved into place only after it is
    re-opened and verified,
  * an existing output is never overwritten without explicit confirmation.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader, PdfWriter

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


@dataclass
class AssemblySection:
    category: str
    paths: list[Path]


@dataclass
class AssemblyReport:
    output: Path
    total_pages: int
    section_pages: dict[str, int] = field(default_factory=dict)
    reopened_ok: bool = False


class OutputExistsError(Exception):
    """Raised when the output exists and overwrite was not confirmed."""


def _image_to_pdf(image: Path, tmpdir: Path) -> Path:
    from PIL import Image

    out = tmpdir / (image.stem + ".pdf")
    with Image.open(image) as im:
        if im.mode in ("RGBA", "P", "LA"):
            im = im.convert("RGB")
        im.save(out, "PDF", resolution=150.0)
    return out


def assemble(
    sections: list[AssemblySection],
    output: Path,
    *,
    overwrite: bool = False,
) -> AssemblyReport:
    output = Path(output)
    if output.exists() and not overwrite:
        raise OutputExistsError(
            f"Output already exists: {output.name}. "
            f"Re-run with --overwrite to replace it."
        )

    writer = PdfWriter()
    section_pages: dict[str, int] = {}
    has_form = False

    with tempfile.TemporaryDirectory(prefix="bewerbungsmappe-") as td:
        tmpdir = Path(td)
        for sec in sections:
            before = len(writer.pages)
            for src in sec.paths:
                if src.suffix.lower() in IMAGE_SUFFIXES:
                    src = _image_to_pdf(src, tmpdir)
                # Use append(), not add_page(): add_page() copies the page but
                # drops the document's /AcroForm, so a filled form (e.g. the
                # Selbstauskunft) loses every text value in the merged file.
                # append() carries the form fields and their resources across.
                reader = PdfReader(str(src))  # read-only; source untouched
                if reader.trailer["/Root"].get("/AcroForm") is not None:
                    has_form = True
                writer.append(reader)
            section_pages[sec.category] = len(writer.pages) - before

        # Force viewers to regenerate text-field appearances (checkbox marks are
        # baked and unaffected). Without this the merged form renders blank.
        if has_form:
            writer.set_need_appearances_writer(True)

        output.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(suffix=".pdf", dir=str(output.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                writer.write(fh)
            # Verify the output reopens and has the expected page count.
            check = PdfReader(str(tmp_path))
            reopened_ok = len(check.pages) == len(writer.pages)
            if not reopened_ok:
                raise RuntimeError("assembled PDF failed reopen verification")
            os.replace(tmp_path, output)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    return AssemblyReport(
        output=output,
        total_pages=len(writer.pages),
        section_pages=section_pages,
        reopened_ok=True,
    )
