"""Check clean review packaging without including model artifacts or secrets."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from zipfile import ZipFile

import pytest

spec = importlib.util.spec_from_file_location("stockpilot_review_zip", Path(__file__).resolve().parents[1] / "scripts/make_review_zip.py")
review_zip = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(review_zip)


def test_exclusion_rules_for_local_secrets_and_caches():
    root = review_zip.ROOT
    for path in (
        "tests/__pycache__/cached.pyc", "docs/.env", "docs/.env.local",
        "reports/private.pem", "src/stockpilot/secret.key", "data/raw/workbook.xlsx",
        "artifacts/model.cbm", "tests/.pytest_cache/test.json",
    ):
        assert not review_zip.should_include(root / path)
    assert review_zip.should_include(root / "scripts/make_review_zip.py")
    assert review_zip.should_include(root / "reports/acceptance.md")


def test_archive_fails_without_lockfile_and_skips_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(review_zip, "ROOT", tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/valid.py").write_text("pass\n")
    (tmp_path / "scripts/__pycache__").mkdir()
    (tmp_path / "scripts/__pycache__/valid.pyc").write_bytes(b"compiled")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/.env").write_text("TOP_SECRET=x")
    with pytest.raises(FileNotFoundError, match="uv.lock"):
        review_zip.make_zip(tmp_path / "bundle.zip")
    (tmp_path / "uv.lock").write_text("version = 1\n")
    included = review_zip.make_zip(tmp_path / "bundle.zip")
    assert "scripts/valid.py" in included
    assert "uv.lock" in included
    with ZipFile(tmp_path / "bundle.zip") as archive:
        names = archive.namelist()
    assert "stockpilot/scripts/valid.py" in names
    assert not any("__pycache__" in name or ".env" in name for name in names)
