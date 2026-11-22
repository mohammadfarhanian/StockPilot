"""Real program interface on a tiny explicitly synthetic workbook."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd


def test_prepare_command_processes_xlsx_and_writes_consistent_reports(tmp_path):
    workbook = tmp_path / "input.xlsx"
    old = pd.DataFrame({
        "Invoice": ["1", "2", "3"],
        "StockCode": ["12345", "12345", "12345"],
        "InvoiceDate": ["2010-11-22", "2010-11-29", "2010-12-06"],
        "Quantity": [8, 12, 300],
        "Price": [2, 2, 2],
    })
    new = pd.DataFrame({
        "InvoiceNo": ["4", "C4", "5", "6"],
        "StockCode": ["12345", "12345", "54321", "12345"],
        "InvoiceDate": ["2010-12-06", "2010-12-06", "2010-12-13", "2010-12-20"],
        "Quantity": [5, -2, 4, 10],
        "UnitPrice": [2, 2, 2, 2],
    })
    with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
        old.to_excel(writer, sheet_name="Year 2009-2010", index=False)
        new.to_excel(writer, sheet_name="Year 2010-2011", index=False)

    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "src")
    result = subprocess.run(
        [sys.executable, str(root / "scripts/prepare.py"), "--workbook", str(workbook)],
        cwd=tmp_path, env=env, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    audit = json.loads((tmp_path / "reports/invoice_audit.json").read_text())
    profile = json.loads((tmp_path / "reports/panel_profile.json").read_text())
    ledger = json.loads((tmp_path / "reports/source_ledger.json").read_text())
    panel = pd.read_csv(tmp_path / "data/processed/sku_week_panel.csv")
    assert ledger["local_workbook_sha256"] == hashlib.sha256(workbook.read_bytes()).hexdigest()
    assert ledger["local_workbook_sha256"] in (tmp_path / "reports/source_ledger.md").read_text()
    assert audit["gross_sales_units"] == 39  # discarded the overlapping old-sheet 300
    assert audit["returns_or_cancellations_units"] == 2
    assert audit["cutover"]["sheets"]["Year 2009-2010"]["rows_excluded_overlap"] == 1
    assert profile["sku_count"] == 2
    assert panel["gross_sales_units"].ge(0).all()
    reconciliation = json.loads((tmp_path / "reports/m0_reconciliation.json").read_text())
    assert reconciliation["gross_units_full_weeks_from_transactions"] == reconciliation["gross_units_in_panel"]
    assert reconciliation["classified_sale_skus"] == audit["sale_skus"]
    assert reconciliation["sale_skus_only_in_excluded_partial_weeks"] == audit["sale_skus"] - profile["sku_count"]
