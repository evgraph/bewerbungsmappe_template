import pytest

from bewerbungsmappe.documents import DocumentResolver


def test_payslips_three_distinct_periods(synthetic_root):
    r = DocumentResolver(synthetic_root)
    item = r.resolve_payslips("documents/payslips/erika", "payslips_tenant1", n=3)
    assert item.ok
    assert len(item.paths) == 3
    # oldest-first ordering
    assert [p.name for p in item.paths] == [
        "Payslip_2026-06-24.pdf",
        "Payslip_2026-07-23.pdf",
        "Payslip_2026-08-24.pdf",
    ]


def test_payslips_duplicate_period_is_error(synthetic_root):
    dup = synthetic_root / "documents" / "payslips" / "erika" / "Payslip_2026-08-15.pdf"
    dup.write_bytes((synthetic_root / "documents" / "payslips" / "erika" / "Payslip_2026-08-24.pdf").read_bytes())
    r = DocumentResolver(synthetic_root)
    item = r.resolve_payslips("documents/payslips/erika", "payslips_tenant1", n=3)
    assert not item.ok
    assert any("duplicate" in e for e in item.errors)


def test_payslips_missing_months_is_error(synthetic_root):
    # remove one so only 2 distinct periods remain
    (synthetic_root / "documents" / "payslips" / "erika" / "Payslip_2026-06-24.pdf").unlink()
    r = DocumentResolver(synthetic_root)
    item = r.resolve_payslips("documents/payslips/erika", "payslips_tenant1", n=3)
    assert not item.ok
    assert any("distinct monthly" in e for e in item.errors)


def test_resolve_glob_skips_do_not_send(synthetic_root):
    bad = synthetic_root / "originals DO NOT SEND"
    bad.mkdir()
    from tests.conftest import _blank_pdf  # type: ignore

    _blank_pdf(bad / "SCHUFA_secret.pdf")
    r = DocumentResolver(synthetic_root)
    item = r.resolve_glob("schufa", ["SCHUFA*.pdf"])
    assert all("DO NOT SEND" not in str(p.parent) for p in item.paths)


@pytest.mark.parametrize("folder", ["original", "_originals", "Originals_unredacted"])
def test_resolve_glob_skips_unredacted_originals(synthetic_root, folder):
    """Any folder whose name contains 'original' is never a source."""
    from tests.conftest import _blank_pdf  # type: ignore

    bad = synthetic_root / "documents" / folder / "statements"
    bad.mkdir(parents=True)
    _blank_pdf(bad / "Kontoauszug_secret.pdf")
    r = DocumentResolver(synthetic_root)
    item = r.resolve_glob("account_statements", ["*Kontoauszug*.pdf"])
    assert not any("original" in str(p).lower() for p in item.paths)


def test_resolve_glob_missing_is_error(synthetic_root):
    r = DocumentResolver(synthetic_root)
    item = r.resolve_glob("employment_contract", ["*Arbeitsvertrag*.pdf"])
    assert not item.ok


def test_resolve_glob_slug_filters_one_tenant(synthetic_root):
    """A per-tenant category keeps only files whose name contains the slug."""
    from tests.conftest import _blank_pdf  # type: ignore

    schufa = synthetic_root / "documents" / "schufa"
    _blank_pdf(schufa / "SCHUFA_Erika.pdf")
    _blank_pdf(schufa / "SCHUFA_Max.pdf")
    r = DocumentResolver(synthetic_root)
    erika = r.resolve_glob("schufa_tenant1", ["SCHUFA*.pdf"], subdir="documents/schufa", slug="Erika")
    assert erika.ok
    assert [p.name for p in erika.paths] == ["SCHUFA_Erika.pdf"]
    # the other tenant's file is excluded
    assert all("Max" not in p.name for p in erika.paths)


def test_per_tenant_manifest_groups_by_person(synthetic_root):
    """build_manifest resolves per-tenant categories using the tenant doc_slug."""
    from bewerbungsmappe.config import ApartmentConfig, DocumentToggles
    from bewerbungsmappe.manifest import build_manifest
    from bewerbungsmappe.profile import load_profile
    from tests.conftest import _blank_pdf  # type: ignore

    schufa = synthetic_root / "documents" / "schufa"
    _blank_pdf(schufa / "SCHUFA_Erika.pdf")
    _blank_pdf(schufa / "SCHUFA_Max.pdf")
    prof = load_profile(synthetic_root / "profile.yaml")
    prof.tenants["t1"].doc_slug = "Erika"
    prof.tenants["t2"].doc_slug = "Max"

    apt = ApartmentConfig(
        application_id="x",
        order=["schufa_tenant1", "schufa_tenant2"],
        documents=DocumentToggles(schufa_tenant1=True, schufa_tenant2=True),
    )
    man = build_manifest(apt, synthetic_root, prof)
    assert [p.name for p in man.items["schufa_tenant1"].paths] == ["SCHUFA_Erika.pdf"]
    assert [p.name for p in man.items["schufa_tenant2"].paths] == ["SCHUFA_Max.pdf"]


def test_hidden_files_are_never_documents(synthetic_root):
    """.gitkeep / .DS_Store in a document folder are silently skipped."""
    hdir = synthetic_root / "documents" / "haustier"
    hdir.mkdir(parents=True, exist_ok=True)
    (hdir / ".gitkeep").write_text("")
    (hdir / ".DS_Store").write_bytes(b"\0")
    r = DocumentResolver(synthetic_root)
    item = r.resolve_glob("haustier_nachweise", ["*"], allow_images=True,
                          subdir="documents/haustier", expect_min=0)
    assert item.paths == [] and item.warnings == []
