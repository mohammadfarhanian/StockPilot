"""Auditable UCI Online Retail II invoice -> observed-sales panel processing.

Transaction sales cannot reveal unmet demand, inventory, stockouts or replenishment.
There is no cancellation-to-original matching; negative quantities are *reported
separately* from positive observed sales, not subtracted from the forecast target.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import re

import pandas as pd

SHEET_OLD = "Year 2009-2010"
SHEET_NEW = "Year 2010-2011"
SOURCE_SHEETS = (SHEET_OLD, SHEET_NEW)
CUTOVER = pd.Timestamp("2010-12-01")
MAX_ASSUMED_ACTIVE_ZERO_WEEKS = 8
# Merchandising SKU rule intentionally excludes fees/postage/discount service codes.
MERCHANDISE_SKU = re.compile(r"^\d{5}[A-Z]?$", re.IGNORECASE)

ALIASES = {
    "invoice_no": ("Invoice", "InvoiceNo"),
    "sku_id": ("StockCode",),
    "invoice_date": ("InvoiceDate",),
    "quantity": ("Quantity",),
    "unit_price": ("Price", "UnitPrice"),
}


def normalize_sheet(sheet: pd.DataFrame, sheet_name: str) -> pd.DataFrame:
    """Normalize either UCI workbook schema; reject ambiguous/missing columns."""
    rename: dict[str, str] = {}
    for standard_name, possible_names in ALIASES.items():
        matching = [column for column in possible_names if column in sheet.columns]
        if len(matching) != 1:
            raise ValueError(
                f"{sheet_name}: expected one source column for {standard_name}; "
                f"found {matching}"
            )
        rename[matching[0]] = standard_name

    standardized = sheet.rename(columns=rename)[list(ALIASES)].copy()
    standardized["invoice_no"] = standardized["invoice_no"].astype("string").str.strip()
    standardized["sku_id"] = standardized["sku_id"].astype("string").str.strip().str.upper()
    standardized["invoice_date"] = pd.to_datetime(
        standardized["invoice_date"], errors="coerce"
    )
    standardized["quantity"] = pd.to_numeric(
        standardized["quantity"], errors="coerce"
    )
    standardized["unit_price"] = pd.to_numeric(
        standardized["unit_price"], errors="coerce"
    )
    standardized["source_sheet"] = sheet_name
    return standardized


def reconcile_sheets(
    sheets: Mapping[str, pd.DataFrame],
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Apply source-year cutover BEFORE reconciliation; don't drop exact line duplicates.

    UCI year sheets overlap in early December 2010. Retaining each sheet's own
    time interval avoids double-counting across sheets without deleting valid
    repeated invoice lines within one source sheet.
    """
    if set(sheets) != set(SOURCE_SHEETS):
        raise ValueError(f"Expected exactly the UCI sheets: {SOURCE_SHEETS}")

    retained: list[pd.DataFrame] = []
    ledger: dict[str, object] = {"cutover": CUTOVER.date().isoformat(), "sheets": {}}
    for sheet_name in SOURCE_SHEETS:
        source = normalize_sheet(sheets[sheet_name], sheet_name)
        selected = (
            source["invoice_date"].lt(CUTOVER)
            if sheet_name == SHEET_OLD
            else source["invoice_date"].ge(CUTOVER)
        )
        # Rows with missing/invalid InvoiceDate cannot have a valid week;
        # retain them for explicit invalid-row auditing rather than silently drop.
        selected = selected | source["invoice_date"].isna()
        retained.append(source.loc[selected].copy())
        ledger["sheets"][sheet_name] = {
            "raw_rows": int(len(source)),
            "rows_excluded_overlap": int((~selected).sum()),
            "rows_retained_for_audit": int(selected.sum()),
        }

    result = pd.concat(retained, ignore_index=True)
    ledger["total_raw_rows"] = sum(x["raw_rows"] for x in ledger["sheets"].values())
    ledger["total_rows_after_cutover"] = int(len(result))
    return result, ledger


def classify_lines(data: pd.DataFrame) -> pd.DataFrame:
    """Classify lines without fabricating negative sales/demand targets."""
    needed = set(ALIASES).union({"source_sheet"})
    if not needed.issubset(data.columns):
        raise ValueError(f"Missing normalized columns: {sorted(needed - set(data))}")
    result = data.copy()
    has_invoice = result["invoice_no"].notna() & result["invoice_no"].ne("")
    valid_sku = result["sku_id"].str.fullmatch(
        MERCHANDISE_SKU.pattern, case=False, na=False
    )
    valid_date = result["invoice_date"].notna()
    valid_quantity = (
        result["quantity"].notna()
        & result["quantity"].ne(0)
        & result["quantity"].mod(1).eq(0)
    )
    valid_price = result["unit_price"].notna() & result["unit_price"].ge(0)
    basic_valid = has_invoice & valid_sku & valid_date & valid_quantity & valid_price
    cancellation = result["invoice_no"].str.upper().str.startswith("C", na=False)
    positive = result["quantity"].gt(0)
    negative = result["quantity"].lt(0)

    result["line_kind"] = "excluded_invalid_or_non_merchandise"
    result.loc[basic_valid & cancellation & positive, "line_kind"] = (
        "excluded_inconsistent_cancellation"
    )
    result.loc[basic_valid & ~cancellation & positive & result["unit_price"].eq(0), "line_kind"] = (
        "excluded_zero_price"
    )
    result.loc[basic_valid & ~cancellation & positive & result["unit_price"].gt(0), "line_kind"] = "sale"
    result.loc[basic_valid & negative, "line_kind"] = "return_or_cancellation"
    return result


def invoice_audit(classified: pd.DataFrame, cutover_ledger: dict) -> dict[str, object]:
    """Counts are nonexclusive only for diagnostics, exclusive for line kinds."""
    grouped = classified["line_kind"].value_counts()
    sale = classified[classified["line_kind"] == "sale"]
    returned = classified[classified["line_kind"] == "return_or_cancellation"]
    output = {
        "source": "UCI Online Retail II (DOI: 10.24432/C5CG6D)",
        "target": "gross positive observed merchandise units; NOT latent demand",
        "line_kinds": {str(k): int(v) for k, v in grouped.items()},
        "gross_sales_units": int(sale["quantity"].sum()),
        "returns_or_cancellations_units": int(-returned["quantity"].sum()),
        "sale_skus": int(sale["sku_id"].nunique()),
        "exact_duplicates_retained": int(
            classified.duplicated(subset=list(ALIASES) + ["source_sheet"]).sum()
        ),
        "invalid_invoice_dates": int(classified["invoice_date"].isna().sum()),
        "negative_quantity_lines": int(classified["quantity"].lt(0).sum()),
        "zero_or_negative_price_lines": int(classified["unit_price"].le(0).sum()),
        "unverified_cancellation_linkage": True,
        "cutover": cutover_ledger,
    }
    if int(grouped.sum()) != len(classified):
        raise AssertionError("Classified lines do not reconcile to retained rows")
    return output


def complete_week_bounds(classified: pd.DataFrame) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Use complete calendar weeks; source opening/closing weeks are partial."""
    observed = classified["invoice_date"].dropna()
    if observed.empty:
        raise ValueError("No valid invoice dates")
    first = observed.min().normalize()
    last = observed.max().normalize()
    first_monday = first - pd.DateOffset(days=int(first.weekday()))
    last_monday = last - pd.DateOffset(days=int(last.weekday()))
    # The workbook does not prove that the opening Monday covers 00:00 onward.
    # Exclude the opening week conservatively even when the first invoice is Monday.
    first_monday += pd.DateOffset(weeks=1)
    # Last week is considered complete only after Sunday 23:59; conservative
    # treatment excludes the last observed week even if last invoice is Sunday.
    last_monday -= pd.DateOffset(weeks=1)
    if first_monday > last_monday:
        raise ValueError("Not enough history for one complete week")
    return first_monday, last_monday


def build_weekly_panel(
    classified: pd.DataFrame,
    *,
    first_complete_week: pd.Timestamp | None = None,
    last_complete_week: pd.Timestamp | None = None,
    max_active_zero_weeks: int = MAX_ASSUMED_ACTIVE_ZERO_WEEKS,
) -> pd.DataFrame:
    """SKU/week gross sales + negative-line units; bounded as-of active proxy.

    After first observed sale, assume a SKU is still offered for up to 8
    consecutive weeks without sales. This is an explicit approximation, not
    observed product availability. It uses only previously observed sales.
    """
    if max_active_zero_weeks < 0:
        raise ValueError("max_active_zero_weeks must be nonnegative")
    if first_complete_week is None or last_complete_week is None:
        low, high = complete_week_bounds(classified)
        first_complete_week = first_complete_week if first_complete_week is not None else low
        last_complete_week = last_complete_week if last_complete_week is not None else high
    first_complete_week = pd.Timestamp(first_complete_week).normalize()
    last_complete_week = pd.Timestamp(last_complete_week).normalize()
    if first_complete_week.weekday() or last_complete_week.weekday():
        raise ValueError("Complete-week boundaries must be Mondays")
    if first_complete_week > last_complete_week:
        raise ValueError("first_complete_week > last_complete_week")
    lines = classified[classified["line_kind"].isin(["sale", "return_or_cancellation"])].copy()
    lines["week_start"] = lines["invoice_date"].dt.to_period("W-SUN").dt.start_time
    lines = lines[lines["week_start"].between(first_complete_week, last_complete_week)]
    if lines.empty or not (lines["line_kind"] == "sale").any():
        raise ValueError("No valid sales in complete calendar weeks")

    lines["gross_sales_units"] = lines["quantity"].where(lines["line_kind"].eq("sale"), 0)
    lines["return_units"] = -lines["quantity"].where(lines["line_kind"].eq("return_or_cancellation"), 0)
    weekly = (
        lines.groupby(["sku_id", "week_start"], as_index=False)[["gross_sales_units", "return_units"]]
        .sum()
    )
    sales = weekly.loc[weekly["gross_sales_units"].gt(0)]
    sku_launches = sales.groupby("sku_id")["week_start"].min()

    all_weeks = pd.date_range(first_complete_week, last_complete_week, freq="W-MON")
    pieces: list[pd.DataFrame] = []
    for sku_id, launch in sku_launches.items():
        sku_weeks = all_weeks[all_weeks >= launch]
        sku_frame = pd.DataFrame({"sku_id": sku_id, "week_start": sku_weeks})
        sku_frame = sku_frame.merge(
            weekly.loc[weekly["sku_id"].eq(sku_id)],
            how="left", on=["sku_id", "week_start"], validate="one_to_one",
        )
        for quantity_col in ("gross_sales_units", "return_units"):
            sku_frame[quantity_col] = sku_frame[quantity_col].fillna(0).astype("int64")
        sale_dates = sku_frame["week_start"].where(sku_frame["gross_sales_units"].gt(0)).ffill()
        idle_weeks = (sku_frame["week_start"] - sale_dates).dt.days // 7
        sku_frame["active_flag"] = idle_weeks.le(max_active_zero_weeks)
        pieces.append(sku_frame)

    panel = pd.concat(pieces, ignore_index=True)
    if panel["gross_sales_units"].lt(0).any() or panel["return_units"].lt(0).any():
        raise AssertionError("Negative observed gross sales or returned units")
    return panel.sort_values(["sku_id", "week_start"]).reset_index(drop=True)


def panel_profile(panel: pd.DataFrame) -> dict[str, object]:
    active = panel[panel["active_flag"]]
    return {
        "panel_rows": int(len(panel)),
        "sku_count": int(panel["sku_id"].nunique()),
        "active_sku_weeks": int(len(active)),
        "assumed_active_zero_sales_weeks": int(active["gross_sales_units"].eq(0).sum()),
        "assumed_inactive_sku_weeks": int((~panel["active_flag"]).sum()),
        "first_complete_week": panel["week_start"].min().date().isoformat(),
        "last_complete_week": panel["week_start"].max().date().isoformat(),
        "max_active_zero_weeks_after_sale": MAX_ASSUMED_ACTIVE_ZERO_WEEKS,
        "activity_is_unverified_proxy": True,
    }


def load_workbook(path: str | Path) -> tuple[pd.DataFrame, dict]:
    """Load both UCI Excel worksheets; no network access or hidden fallback."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(
            f"UCI workbook missing at {path}; use scripts/prepare.py --download "
            "or place the file there manually"
        )
    with pd.ExcelFile(path, engine="openpyxl") as xls:
        if set(xls.sheet_names) != set(SOURCE_SHEETS):
            raise ValueError(f"Unexpected workbook sheets {xls.sheet_names}")
        sheets = {
            name: pd.read_excel(
                xls, sheet_name=name,
                dtype={"Invoice": "string", "InvoiceNo": "string", "StockCode": "string"},
            )
            for name in SOURCE_SHEETS
        }
    return reconcile_sheets(sheets)
