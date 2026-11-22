from __future__ import annotations

import pandas as pd
import pytest

from stockpilot.data import (
    SHEET_NEW,
    SHEET_OLD,
    build_weekly_panel,
    classify_lines,
    complete_week_bounds,
    invoice_audit,
    normalize_sheet,
    panel_profile,
    reconcile_sheets,
)


def old_source(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(
        rows, columns=["Invoice", "StockCode", "InvoiceDate", "Quantity", "Price"]
    )


def new_source(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(
        rows, columns=["InvoiceNo", "StockCode", "InvoiceDate", "Quantity", "UnitPrice"]
    )


def classified(rows: list[tuple]) -> pd.DataFrame:
    return classify_lines(normalize_sheet(new_source(rows), SHEET_NEW))


def test_schema_aliases_preserve_sku_as_string():
    for sheet, name in [(old_source([("1", "01234", "2010-11-29", 1, 2)]), SHEET_OLD),
                        (new_source([("2", "01234", "2010-12-01", 1, 2)]), SHEET_NEW)]:
        normalized = normalize_sheet(sheet, name)
        assert normalized.loc[0, "sku_id"] == "01234"
        assert normalized.loc[0, "quantity"] == 1


def test_missing_or_ambiguous_schema_errors():
    with pytest.raises(ValueError, match="invoice_no"):
        normalize_sheet(pd.DataFrame({"StockCode": ["12345"]}), SHEET_NEW)
    mixed = new_source([("2", "12345", "2010-12-01", 1, 2)])
    mixed["Invoice"] = mixed["InvoiceNo"]
    with pytest.raises(ValueError, match="invoice_no"):
        normalize_sheet(mixed, SHEET_NEW)


def test_cross_sheet_overlap_dropped_without_erasing_same_sheet_duplicates():
    sheets = {
        SHEET_OLD: old_source([
            ("1", "12345", "2010-11-30", 10, 2),
            ("2", "12345", "2010-12-06", 77, 2),  # duplicated calendar span
        ]),
        SHEET_NEW: new_source([
            ("3", "12345", "2010-12-06", 3, 2),
            ("3", "12345", "2010-12-06", 3, 2),  # potentially legitimate repeat
            ("4", "12345", None, 1, 2),           # invalid date audit retained
        ]),
    }
    merged, ledger = reconcile_sheets(sheets)
    result = classify_lines(merged)
    audit = invoice_audit(result, ledger)
    assert ledger["total_raw_rows"] == 5
    assert ledger["total_rows_after_cutover"] == 4
    assert ledger["sheets"][SHEET_OLD]["rows_excluded_overlap"] == 1
    assert audit["gross_sales_units"] == 16
    assert audit["exact_duplicates_retained"] == 1
    assert audit["invalid_invoice_dates"] == 1
    assert sum(audit["line_kinds"].values()) == 4


def test_return_cancellation_not_subtracted_from_gross_observed_sales():
    data = classified([
        ("100", "12345", "2020-01-06", 10, 4),
        ("C100", "12345", "2020-01-06", -4, 4),
        ("100", "12345", "2020-01-06", -3, 4),
        ("C101", "12345", "2020-01-06", 5, 4),  # inconsistent
        ("101", "12345", "2020-01-06", 7, 0),    # free item
        ("102", "POST", "2020-01-06", 50, 4),   # service code
        ("103", "12345", "2020-01-06", 2.5, 4), # bad integer quantity
    ])
    counts = data["line_kind"].value_counts().to_dict()
    assert counts["sale"] == 1
    assert counts["return_or_cancellation"] == 2
    assert counts["excluded_inconsistent_cancellation"] == 1
    assert counts["excluded_zero_price"] == 1
    assert counts["excluded_invalid_or_non_merchandise"] == 2
    audit = invoice_audit(data, {"test": True})
    assert audit["gross_sales_units"] == 10
    assert audit["returns_or_cancellations_units"] == 7


def test_zero_weeks_only_after_launch_and_inactivity_is_as_of():
    data = classified([
        ("1", "12345", "2020-01-06", 3, 1),
        ("2", "12345", "2020-02-10", 1, 1),
        ("3", "54321", "2020-01-27", 2, 1),
        ("C3", "54321", "2020-02-03", -3, 1),
    ])
    panel = build_weekly_panel(
        data, first_complete_week="2020-01-06", last_complete_week="2020-02-17",
        max_active_zero_weeks=2,
    )
    sku1 = panel.loc[panel["sku_id"] == "12345"].set_index("week_start")
    assert sku1.loc[pd.Timestamp("2020-01-06"), "gross_sales_units"] == 3
    assert sku1.loc[pd.Timestamp("2020-01-13"), "active_flag"]
    assert not sku1.loc[pd.Timestamp("2020-01-27"), "active_flag"]
    assert sku1.loc[pd.Timestamp("2020-02-10"), "active_flag"]  # reactivation
    sku2 = panel.loc[panel["sku_id"] == "54321"].set_index("week_start")
    assert pd.Timestamp("2020-01-06") not in sku2.index  # no prelaunch zero
    assert sku2.loc[pd.Timestamp("2020-02-03"), "gross_sales_units"] == 0
    assert sku2.loc[pd.Timestamp("2020-02-03"), "return_units"] == 3
    assert panel["gross_sales_units"].min() >= 0
    assert panel["return_units"].min() >= 0


def test_future_quantity_perturbation_does_not_change_past_panel():
    rows = [("1", "12345", "2020-01-06", 3, 1),
            ("2", "12345", "2020-01-20", 1, 1)]
    base = build_weekly_panel(classified(rows),
        first_complete_week="2020-01-06", last_complete_week="2020-02-10")
    changed = build_weekly_panel(classified(rows[:-1] + [("2", "12345", "2020-01-20", 5000, 1)]),
        first_complete_week="2020-01-06", last_complete_week="2020-02-10")
    pd.testing.assert_frame_equal(
        base.loc[base["week_start"].le("2020-01-13")].reset_index(drop=True),
        changed.loc[changed["week_start"].le("2020-01-13")].reset_index(drop=True),
    )


def test_complete_calendar_week_boundaries_drop_partial_ends():
    data = classified([
        ("1", "12345", "2020-01-07", 3, 1),  # initial Tuesday partial week
        ("2", "12345", "2020-01-13", 4, 1),
        ("3", "12345", "2020-01-23", 1, 1),  # last partial week
    ])
    assert complete_week_bounds(data) == (pd.Timestamp("2020-01-13"), pd.Timestamp("2020-01-13"))
    panel = build_weekly_panel(data)
    assert panel["gross_sales_units"].sum() == 4
    assert panel_profile(panel)["panel_rows"] == 1


def test_invalid_range_and_zero_history_rejected():
    data = classified([("1", "12345", "2020-01-06", 3, 1)])
    with pytest.raises(ValueError, match="nonnegative"):
        build_weekly_panel(data, first_complete_week="2020-01-06", last_complete_week="2020-02-01", max_active_zero_weeks=-1)
    with pytest.raises(ValueError, match="Mondays"):
        build_weekly_panel(data, first_complete_week="2020-01-07", last_complete_week="2020-01-20")
    with pytest.raises(ValueError, match="No valid sales"):
        build_weekly_panel(data, first_complete_week="2020-02-03", last_complete_week="2020-02-10")


def test_reject_missing_workbook(tmp_path):
    from stockpilot.data import load_workbook
    with pytest.raises(FileNotFoundError, match="UCI workbook missing"):
        load_workbook(tmp_path / "missing.xlsx")


def test_first_observed_monday_is_treated_as_partial_week():
    data = classified([
        ("1", "12345", "2020-01-06 12:00:00", 3, 1),
        ("2", "12345", "2020-01-13 12:00:00", 4, 1),
        ("3", "12345", "2020-01-20 10:00:00", 1, 1),
    ])
    assert complete_week_bounds(data) == (pd.Timestamp("2020-01-13"), pd.Timestamp("2020-01-13"))
