"""Document discovery and selection on the data root.

Explicit naming conventions and selection rules. When a selection is ambiguous
the resolver reports it rather than guessing. Nothing here reads document
*contents* beyond what pypdf needs to confirm a file is a readable PDF; no
sensitive values are logged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .paths import NON_DOCUMENT_FOLDERS

# Category keys used across config, resolver and merge.
#
# Two styles coexist:
#   * COMBINED categories (schufa, id_copies, employment_contract) bundle both
#     tenants' files into one section — the historical default.
#   * PER-TENANT categories (…_tenant1/…_tenant2, plus anmeldung_tenant{1,2})
#     split documents by person so a package can be grouped "tenant 1's docs,
#     then tenant 2's". An apartment's `order` selects whichever style it wants.
CATEGORIES = [
    "begleitschreiben",
    "selbstauskunft",
    "schufa",
    "mietschuldenfreiheit",
    "payslips_tenant1",
    "payslips_tenant2",
    "id_copies",
    "account_statements",
    "employment_contract",
    # Per-tenant variants (opt-in via apartment `order` + document toggles).
    "schufa_tenant1",
    "schufa_tenant2",
    "id_copies_tenant1",
    "id_copies_tenant2",
    "anmeldung_tenant1",
    "anmeldung_tenant2",
    "employment_contract_tenant1",
    "employment_contract_tenant2",
    # Pet-permission request (generated) + its supporting documents.
    "haustierantrag",
    "haustier_nachweise",
]

# Mandatory categories cannot be silently omitted.
MANDATORY = {
    "begleitschreiben",
    "selbstauskunft",
    "schufa",
    "mietschuldenfreiheit",
    "payslips_tenant1",
    "payslips_tenant2",
}

DEFAULT_ORDER = [
    "begleitschreiben",
    "photo",
    "selbstauskunft",
    "schufa",
    "mietschuldenfreiheit",
    "payslips_tenant1",
    "payslips_tenant2",
    "id_copies",
    "account_statements",
    "employment_contract",
]

# Named document orders, selectable per application with `order_preset:`.
# Only categories that are also switched on under `documents:` are included,
# so a preset may list more than an application uses.
ORDER_PRESETS: dict[str, list[str]] = {
    "default": DEFAULT_ORDER,
    # Forms first, then the household's Mietschuldenfreiheit, then everything
    # of tenant 1, then everything of tenant 2, then pet proofs. The layout most
    # landlord applications use.
    "per_tenant_blocks": [
        "begleitschreiben",
        "photo",
        "selbstauskunft",
        "haustierantrag",
        "mietschuldenfreiheit",
        "id_copies_tenant1",
        "anmeldung_tenant1",
        "schufa_tenant1",
        "payslips_tenant1",
        "employment_contract_tenant1",
        "id_copies_tenant2",
        "anmeldung_tenant2",
        "schufa_tenant2",
        "payslips_tenant2",
        "employment_contract_tenant2",
        "haustier_nachweise",
        "account_statements",
    ],
}

PDF_SUFFIXES = {".pdf"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}

# YYYY-MM or YYYY-MM-DD embedded in a filename -> the monthly period.
_PERIOD_RE = re.compile(r"(20\d{2})[-_.](0[1-9]|1[0-2])(?:[-_.](\d{2}))?")


@dataclass
class ResolvedItem:
    category: str
    paths: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and bool(self.paths)


def _period_of(path: Path) -> str | None:
    m = _PERIOD_RE.search(path.name)
    return f"{m.group(1)}-{m.group(2)}" if m else None


def _is_readable_pdf(path: Path) -> bool:
    try:
        from pypdf import PdfReader

        PdfReader(str(path))
        return True
    except Exception:
        return False


@dataclass
class DocumentResolver:
    data_root: Path

    # ---- payslips --------------------------------------------------------
    def resolve_payslips(self, tenant_dir: str, category: str, n: int = 3) -> ResolvedItem:
        """Select the `n` most recent *distinct* monthly periods for a tenant.

        Rule: each file must carry an explicit YYYY-MM(-DD) period in its name.
        - Two files for the same month -> ambiguity error (don't choose).
        - A single multi-month file (no choice to make) is accepted as-is but
          flagged so the reviewer confirms it covers the right periods.
        - Fewer than `n` distinct periods -> error (missing months).
        """
        item = ResolvedItem(category=category)
        base = self.data_root / tenant_dir
        if not base.is_dir():
            item.errors.append(f"payslip folder missing: {tenant_dir}/")
            return item

        files = sorted(p for p in base.iterdir() if p.suffix.lower() in PDF_SUFFIXES)
        if not files:
            item.errors.append(f"no payslip PDFs in {tenant_dir}/")
            return item

        dated: dict[str, list[Path]] = {}
        undated: list[Path] = []
        for f in files:
            period = _period_of(f)
            if period:
                dated.setdefault(period, []).append(f)
            else:
                undated.append(f)

        # A single file with no parseable period: accept but warn (can't verify).
        if not dated and len(files) == 1:
            item.paths = files
            item.warnings.append(
                f"{files[0].name}: no period in filename — cannot verify it "
                f"covers the {n} most recent months; confirm manually."
            )
            return item

        for period, group in dated.items():
            if len(group) > 1:
                names = ", ".join(p.name for p in group)
                item.errors.append(f"duplicate payslips for {period}: {names}")
        if undated:
            item.warnings.append(
                "ignored file(s) without a period in the name: "
                + ", ".join(p.name for p in undated)
            )

        periods_sorted = sorted(dated.keys(), reverse=True)
        chosen = periods_sorted[:n]
        if len(chosen) < n:
            item.errors.append(
                f"only {len(chosen)} distinct monthly payslip period(s) found, "
                f"need {n} (have: {', '.join(periods_sorted) or 'none'})"
            )
        # oldest-first within the package
        for period in sorted(chosen):
            if not item.errors:
                item.paths.append(dated[period][0])
        return item

    # ---- single/simple categories ---------------------------------------
    def resolve_glob(
        self,
        category: str,
        patterns: list[str],
        *,
        expect_min: int = 1,
        allow_images: bool = False,
        subdir: str | None = None,
        slug: str | None = None,
    ) -> ResolvedItem:
        """Resolve a category by filename patterns (case-insensitive glob).

        If `subdir` is given and exists, the search is scoped to it; otherwise
        it falls back to the whole data root (minus do-not-send folders).
        If `slug` is given, only files whose name contains it (case-insensitive)
        are kept — used to pick one tenant's documents out of a shared folder.
        """
        item = ResolvedItem(category=category)
        base = self.data_root
        if subdir:
            cand = self.data_root / subdir
            if cand.is_dir():
                base = cand
        # Order by pattern priority: all files matching the first pattern (sorted
        # among themselves), then the second pattern's, etc. This lets a category
        # lead with its primary document (e.g. the signed Bescheinigung) and
        # append supporting files (e.g. Umsatzdetails proofs) in a stable order.
        seen: set[Path] = set()
        uniq = []
        for pat in patterns:
            for h in sorted(self._iglob(pat, base)):
                if h not in seen:
                    seen.add(h)
                    uniq.append(h)
        if slug:
            uniq = [h for h in uniq if slug.lower() in h.name.lower()]

        allowed = PDF_SUFFIXES | (IMAGE_SUFFIXES if allow_images else set())
        for h in uniq:
            if h.suffix.lower() not in allowed:
                item.warnings.append(f"unexpected format ignored: {h.name}")
                continue
            if h.suffix.lower() in PDF_SUFFIXES and not _is_readable_pdf(h):
                item.errors.append(f"cannot read PDF: {h.name}")
                continue
            item.paths.append(h)

        if len(item.paths) < expect_min:
            item.errors.append(
                f"{category}: expected at least {expect_min} file(s), "
                f"found {len(item.paths)}"
            )
        return item

    def _iglob(self, pattern: str, base: Path | None = None) -> list[Path]:
        """Case-insensitive recursive glob under `base` (default: data root)."""
        root = base or self.data_root
        rx = re.compile(
            "^" + re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".") + "$",
            re.IGNORECASE,
        )
        return [
            p
            for p in root.rglob("*")
            if p.is_file() and rx.match(p.name)
            # hidden files (.gitkeep, .DS_Store) are never documents
            and not p.name.startswith(".")
            # never select from an "originals DO NOT SEND"-style / archive folder
            and "do not send" not in str(p.parent).lower()
            and "/archive/" not in (str(p.parent).lower() + "/")
            # unredacted originals live in documents/_originals/ (or original/,
            # originals/, …) — never send them
            and not any("original" in part.lower() for part in p.relative_to(root).parts[:-1])
            # docs/forms/ holds blank and built forms, never package documents
            and not any(part in NON_DOCUMENT_FOLDERS for part in p.relative_to(root).parts[:-1])
        ]
