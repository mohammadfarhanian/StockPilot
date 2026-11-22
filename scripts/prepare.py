"""Prepare StockPilot M0 from real UCI Online Retail II workbook."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import urllib.request
import zipfile

from stockpilot.data import (
    build_weekly_panel,
    classify_lines,
    invoice_audit,
    load_workbook,
    panel_profile,
)

SOURCE = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
CITATION = "Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D"
WORKBOOK_NAME = "online_retail_II.xlsx"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def acquire(workbook: Path) -> None:
    """Download the upstream zip and extract only the expected workbook."""
    if workbook.exists():
        print(f"Using existing workbook: {workbook}")
        return
    workbook.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="stockpilot-") as temporary_dir:
        archive = Path(temporary_dir) / "upstream.zip"
        print(f"Downloading official UCI archive: {SOURCE}")
        with urllib.request.urlopen(SOURCE, timeout=120) as response, archive.open("wb") as target:
            shutil.copyfileobj(response, target)
        with zipfile.ZipFile(archive) as zf:
            matching = [name for name in zf.namelist() if Path(name).name.lower() == WORKBOOK_NAME.lower()]
            if len(matching) != 1:
                raise ValueError(f"Could not identify UCI workbook in archive: {zf.namelist()}")
            info = zf.getinfo(matching[0])
            if info.file_size > 100_000_000:
                raise ValueError("Unexpected UCI workbook size")
            with zf.open(info) as src, workbook.open("wb") as dst:
                shutil.copyfileobj(src, dst)
    print(f"Saved {workbook}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download the official UCI workbook")
    parser.add_argument("--workbook", type=Path, default=Path("data/raw/online_retail_II.xlsx"))
    args = parser.parse_args()
    if args.download:
        acquire(args.workbook)
    classified, cutover = load_workbook(args.workbook)
    classified = classify_lines(classified)
    audit = invoice_audit(classified, cutover)
    panel = build_weekly_panel(classified)
    profile = panel_profile(panel)
    report_dir = Path("reports")
    output_dir = Path("data/processed")
    report_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    ledger = {
        "source_name": "UCI Online Retail II",
        "source_url": "https://archive.ics.uci.edu/dataset/502/online+retail+ii",
        "archive_url": SOURCE,
        "doi": "10.24432/C5CG6D",
        "citation": CITATION,
        "source_license": "CC BY 4.0",
        "local_workbook": str(args.workbook),
        "local_workbook_sha256": sha256(args.workbook),
        "model_claims": "historical observed sales only; actual available inventory and latent demand unknown",
    }
    (report_dir / "source_ledger.json").write_text(json.dumps(ledger, indent=2) + "\n")
    (report_dir / "source_ledger.md").write_text(
        "# UCI Online Retail II — source ledger\n\n"
        f"- Source: {ledger['source_url']}\n"
        f"- Archive: {ledger['archive_url']}\n"
        f"- DOI: {ledger['doi']}\n"
        f"- License: {ledger['source_license']}\n"
        f"- Citation: {ledger['citation']}\n"
        f"- Workbook: `{ledger['local_workbook']}`\n"
        f"- SHA-256: `{ledger['local_workbook_sha256']}`\n"
        "- Limitation: public transactions measure observed sales, not full demand; "
        "on-hand inventory and supplier information are unknown.\n"
    )
    (report_dir / "invoice_audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    (report_dir / "panel_profile.json").write_text(json.dumps(profile, indent=2) + "\n")
    # Explain why some sale SKUs do not appear in the conservative full-week panel.
    all_sale_ids = set(classified.loc[classified["line_kind"].eq("sale"), "sku_id"].astype(str))
    panel_ids = set(panel["sku_id"].astype(str))
    missing_skus = sorted(all_sale_ids - panel_ids)
    if not panel_ids.issubset(all_sale_ids):
        raise AssertionError("Panel contains SKUs without classified sales")
    usable_sales = classified.loc[classified["line_kind"].eq("sale")].copy()
    usable_sales["week_start"] = usable_sales["invoice_date"].dt.to_period("W-SUN").dt.start_time
    in_full_weeks = usable_sales["week_start"].between(
        panel["week_start"].min(), panel["week_start"].max()
    )
    reconciliation = {
        "classified_sale_skus": len(all_sale_ids),
        "full_week_panel_skus": len(panel_ids),
        "sale_skus_only_in_excluded_partial_weeks": len(missing_skus),
        "excluded_sku_examples_first_10": missing_skus[:10],
        "gross_units_full_weeks_from_transactions": int(usable_sales.loc[in_full_weeks, "quantity"].sum()),
        "gross_units_in_panel": int(panel["gross_sales_units"].sum()),
        "gross_units_excluded_in_boundary_weeks": int(usable_sales.loc[~in_full_weeks, "quantity"].sum()),
        "exact_duplicate_lines_retained_pending_source_semantics_review": audit["exact_duplicates_retained"],
        "overlap_rows_excluded_by_fixed_cutover": cutover["sheets"]["Year 2009-2010"]["rows_excluded_overlap"],
        "unverified_product_availability": True,
    }
    if reconciliation["gross_units_full_weeks_from_transactions"] != reconciliation["gross_units_in_panel"]:
        raise AssertionError("Full-week panel gross units do not reconcile")
    if reconciliation["sale_skus_only_in_excluded_partial_weeks"] != (len(all_sale_ids) - len(panel_ids)):
        raise AssertionError("Panel SKU source reconciliation failed")
    (report_dir / "m0_reconciliation.json").write_text(json.dumps(reconciliation, indent=2) + "\n")
    panel.to_csv(output_dir / "sku_week_panel.csv", index=False, date_format="%Y-%m-%d")
    print(json.dumps({"invoice_audit": audit, "panel_profile": profile}, indent=2))
    print("M0 real-source outputs written to reports/ and data/processed/")


if __name__ == "__main__":
    main()
