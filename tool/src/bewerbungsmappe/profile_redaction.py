"""Build redacted copies of the profile documents, driven by a redaction file.

Unredacted originals live in ``docs/_originals/`` (any folder whose name
contains "original" is never selected for a package). This module writes the
redacted copies the packages are built from into ``docs/`` — same sub-paths.

What happens to each PDF under the originals folder is decided by
``docs/redaction.yaml`` (NEVER committed — it records
where personal numbers sit on your scans)::

    scans:                      # scanned IDs: draw boxes, then flatten to one image
      passports/Passport_A.pdf:
        - {page: 0, rect: [284, 78, 312, 138]}   # CAN (Zugangsnummer)
      passports/Passport_B.pdf: []               # flatten only (boxes already drawn)
    text_redact:                # text PDFs: true removal of IBAN / Steuer-ID / SV-Nr.
      - "payslips/**/*.pdf"
    patterns:                   # optional extra regexes for text_redact files
      - {regex: '^\\d{3}/\\d{3}/\\d{5}$', label: "Steuernummer geschwärzt"}
    dpi: 200

Everything else is copied unchanged. A scan is *flattened* because a vector
box over a scan is not redaction — the pixels underneath survive; a text
payslip gets real text removal (PyMuPDF ``apply_redactions``).

``verify_tree`` re-reads the output and reports anything that still looks
like a full IBAN, a Steuer-ID or an SV-Nr., and any scan that still has a text
layer or more than one image. Findings name the file/page, never the value.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import yaml

from .paths import NON_DOCUMENT_FOLDERS
from .redact import find_iban_spans, mask_iban

FOOTER_FRACTION = 0.88   # IBANs below this page-height share are letterhead footers
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
PHOTO_FOLDERS = ("photo", "haustier")  # images there are copied, not skipped
SVNR = re.compile(r"^\d{8}[A-Z]\d{3}$")      # Sozialversicherungsnummer
# steuerliche Identifikationsnummer: 11 digits, never a leading 0 — which also
# keeps German mobile numbers (0176…, 11 digits) from matching.
STEUER_ID = re.compile(r"^[1-9]\d{10}$")


class RedactionConfigError(ValueError):
    pass


@dataclass
class RedactionConfig:
    scans: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    text_redact: list[str] = field(default_factory=list)
    patterns: list[tuple[re.Pattern[str], str]] = field(default_factory=list)
    dpi: int = 200

    @classmethod
    def load(cls, path: str | Path) -> RedactionConfig:
        p = Path(path)
        if not p.is_file():
            raise RedactionConfigError(
                f"redaction config not found: {p} — run `bewerbungsmappe init` or copy tool/examples/redaction.example.yaml there"
            )
        d = yaml.safe_load(p.read_text()) or {}
        scans: dict[str, list[dict[str, Any]]] = {}
        for rel, boxes in (d.get("scans") or {}).items():
            norm = []
            for b in boxes or []:
                r = b.get("rect") if isinstance(b, dict) else b
                if not r or len(r) != 4:
                    raise RedactionConfigError(f"scans.{rel}: each box needs rect [x0,y0,x1,y1]")
                norm.append({"page": int(b.get("page", 0)) if isinstance(b, dict) else 0,
                             "rect": [float(x) for x in r]})
            scans[str(rel)] = norm
        pats = []
        for e in d.get("patterns") or []:
            try:
                pats.append((re.compile(e["regex"]), str(e.get("label", "geschwärzt"))))
            except (KeyError, re.error) as ex:
                raise RedactionConfigError(f"bad pattern {e!r}: {ex}") from ex
        return cls(
            scans=scans,
            text_redact=[str(g) for g in d.get("text_redact") or []],
            patterns=pats,
            dpi=int(d.get("dpi", 200)),
        )

    def action_for(self, rel: str) -> str:
        if rel in self.scans:
            return "scan"
        if any(fnmatch(rel, g) for g in self.text_redact):
            return "text"
        return "copy"


def _is_original_dir(rel: Path) -> bool:
    """Skipped when walking docs/: originals folders and docs/forms/."""
    return any(
        "original" in part.lower() or part in NON_DOCUMENT_FOLDERS for part in rel.parts[:-1]
    )


def flatten_scan(src: Path, dst: Path, boxes: list[dict[str, Any]], dpi: int) -> int:
    import pymupdf

    doc = pymupdf.open(str(src))
    out = pymupdf.open()
    for i, page in enumerate(doc):
        for b in boxes:
            if b["page"] == i:
                page.draw_rect(pymupdf.Rect(*b["rect"]), color=(0, 0, 0), fill=(0, 0, 0))
        pix = page.get_pixmap(dpi=dpi)
        np_ = out.new_page(width=page.rect.width, height=page.rect.height)
        np_.insert_image(np_.rect, stream=pix.tobytes("jpeg", jpg_quality=85))
    out.save(str(dst), garbage=4, deflate=True)
    n = doc.page_count
    doc.close()
    out.close()
    return n


def redact_text_pdf(
    src: Path, dst: Path, extra: list[tuple[re.Pattern[str], str]] | None = None
) -> dict[str, int]:
    """True removal of IBANs (masked to the last 4), Steuer-IDs, SV-Nrn and any
    extra patterns. Returns counts per kind."""
    import pymupdf

    doc = pymupdf.open(str(src))
    n = {"iban": 0, "steuerid": 0, "svnr": 0, "extra": 0}
    for page in doc:
        marks: list[tuple[Any, str]] = []
        for rect, iban in find_iban_spans(page):
            marks.append((rect, mask_iban(iban)))
            n["iban"] += 1
        for w in page.get_text("words"):
            tok = w[4].strip(":;,.")
            if SVNR.match(tok):
                marks.append((pymupdf.Rect(w[:4]), "SV-Nr. geschwärzt"))
                n["svnr"] += 1
            elif STEUER_ID.match(tok):
                marks.append((pymupdf.Rect(w[:4]), "Steuer-ID geschwärzt"))
                n["steuerid"] += 1
            else:
                for rx, label in extra or []:
                    if rx.match(tok):
                        marks.append((pymupdf.Rect(w[:4]), label))
                        n["extra"] += 1
                        break
        for r, _ in marks:
            page.add_redact_annot(r, fill=(0, 0, 0))
        if marks:
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
            for r, label in marks:
                if label.startswith("••••"):
                    page.draw_rect(r, color=(1, 1, 1), fill=(1, 1, 1))
                    page.insert_text(pymupdf.Point(r.x0, r.y1 - 1.5), label,
                                     fontsize=max(6, min(8, r.height)), color=(0.2, 0.2, 0.2))
    doc.save(str(dst), garbage=4, deflate=True)
    doc.close()
    return n


def redact_tree(src_dir: str | Path, out_dir: str | Path, cfg: RedactionConfig) -> list[str]:
    """Process every file under ``src_dir`` into ``out_dir``. Returns a log."""
    src_dir, out_dir = Path(src_dir).resolve(), Path(out_dir).resolve()
    if src_dir == out_dir:
        raise RedactionConfigError("output folder must differ from the originals folder")
    log: list[str] = []
    seen_scans = set()
    for f in sorted(src_dir.rglob("*")):
        if not f.is_file() or f.name.startswith(".") or f.suffix.lower() in (".yaml", ".yml"):
            continue
        rel = f.relative_to(src_dir)
        if _is_original_dir(rel):
            continue
        key = rel.as_posix()
        dst = out_dir / rel
        if dst.resolve().is_relative_to(src_dir):
            raise RedactionConfigError(f"refusing to write into the originals folder: {key}")
        if f.suffix.lower() in IMAGE_SUFFIXES and rel.parts[0] in PHOTO_FOLDERS:
            # photos (applicant, pet) carry no numbers: copied as they are
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            log.append(f"copy  {key}: photo, unchanged")
            continue
        if f.suffix.lower() != ".pdf":
            log.append(f"SKIP {key}: not a PDF — convert it, or redact by hand")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        action = cfg.action_for(key)
        if action == "scan":
            seen_scans.add(key)
            pages = flatten_scan(f, dst, cfg.scans[key], cfg.dpi)
            log.append(f"scan  {key}: flattened {pages} page(s), {len(cfg.scans[key])} box(es)")
        elif action == "text":
            n = redact_text_pdf(f, dst, cfg.patterns)
            log.append(f"text  {key}: " + ", ".join(f"{k}={v}" for k, v in n.items() if v or k != "extra"))
        else:
            shutil.copy2(f, dst)
            log.append(f"copy  {key}: unchanged")
    for key in sorted(set(cfg.scans) - seen_scans):
        log.append(f"WARN  scans.{key} in redaction.yaml matches no file")
    return log


def verify_tree(out_dir: str | Path, cfg: RedactionConfig | None = None) -> list[str]:
    """Findings that suggest something sensitive survived. Entries starting with
    "note " are informational (footer IBANs of the issuing bank/insurer); any
    other entry is a leak. ``leaks(verify_tree(...)) == []`` means clean."""
    import pymupdf

    out_dir = Path(out_dir)
    findings: list[str] = []
    for f in sorted(out_dir.rglob("*.pdf")):
        rel = f.relative_to(out_dir)
        if _is_original_dir(rel):
            continue
        key = rel.as_posix()
        with pymupdf.open(str(f)) as doc:
            for i, page in enumerate(doc, 1):
                for rect, _iban in find_iban_spans(page):
                    if rect.y0 > FOOTER_FRACTION * page.rect.height:
                        findings.append(f"note {key} p{i}: IBAN in the page footer "
                                        "(sender's own bank details?) — left as is")
                    else:
                        findings.append(f"{key} p{i}: full IBAN still readable")
                toks = [w[4].strip(":;,.") for w in page.get_text("words")]
                if any(SVNR.match(t) for t in toks):
                    findings.append(f"{key} p{i}: SV-Nr.-like number still readable")
                if any(STEUER_ID.match(t) for t in toks):
                    findings.append(f"{key} p{i}: 11-digit (Steuer-ID-like) number still readable")
                if cfg and key in cfg.scans:
                    if page.get_text().strip():
                        findings.append(f"{key} p{i}: scan still has a text layer")
                    if len(page.get_images()) != 1:
                        findings.append(f"{key} p{i}: scan is not a single flattened image")
    return findings


def leaks(findings: list[str]) -> list[str]:
    return [f for f in findings if not f.startswith("note ")]
