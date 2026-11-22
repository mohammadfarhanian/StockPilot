"""As-of features for a one-week-ahead *observed-sales* forecast.

At the end of week t, every feature uses sales in weeks <= t. The one-step
label is sales in week t+1. Do not use the t+1 active flag for eligibility.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MODEL_FEATURES = [
    "sku_id", "lag_1", "lag_4", "lag_8", "mean_4", "mean_8",
    "std_8", "zero_fraction_8", "weeks_since_first_sale", "week_sin", "week_cos",
]
NUMERIC_FEATURES = [name for name in MODEL_FEATURES if name != "sku_id"]
MIN_HISTORY_WEEKS = 8


def make_asof_features(panel: pd.DataFrame) -> pd.DataFrame:
    """Make cutoff-safe features and next-week labels for training evaluation.

    ``lag_1`` is sales from the as-of week t (one week before target t+1).
    ``lag_4`` is t-3, and ``lag_8`` is t-7. All rolling windows include t.
    A negative or missing gross-sales input is an error, not a training value.
    """
    needed = {"sku_id", "week_start", "gross_sales_units", "active_flag"}
    if not needed.issubset(panel.columns):
        raise ValueError(f"Panel missing required columns: {sorted(needed - set(panel))}")
    result = panel.copy()
    result["week_start"] = pd.to_datetime(result["week_start"], errors="raise")
    result["sku_id"] = result["sku_id"].astype(str)
    if result[["sku_id", "week_start"]].duplicated().any():
        raise ValueError("Duplicate SKU/week keys")
    if (result["week_start"].dt.weekday != 0).any():
        raise ValueError("Every week_start must be Monday")
    if result["gross_sales_units"].isna().any() or result["gross_sales_units"].lt(0).any() or not np.isfinite(result["gross_sales_units"].to_numpy(dtype=float)).all():
        raise ValueError("Gross observed sales must be nonnegative and nonmissing")
    if result["active_flag"].isna().any():
        raise ValueError("active_flag must not be missing")
    result = result.sort_values(["sku_id", "week_start"]).reset_index(drop=True)
    by_sku = result.groupby("sku_id", sort=False)
    gap = by_sku["week_start"].diff().dropna()
    if not gap.dt.days.eq(7).all():
        raise ValueError("Weekly panel must be contiguous after each SKU's first sale")

    sales = by_sku["gross_sales_units"]
    result["lag_1"] = result["gross_sales_units"].astype(float)
    result["lag_4"] = sales.shift(3).astype(float)
    result["lag_8"] = sales.shift(7).astype(float)
    result["mean_4"] = sales.transform(lambda x: x.rolling(4, min_periods=4).mean())
    result["mean_8"] = sales.transform(lambda x: x.rolling(8, min_periods=8).mean())
    result["std_8"] = sales.transform(lambda x: x.rolling(8, min_periods=8).std(ddof=0))
    result["zero_fraction_8"] = sales.transform(
        lambda x: x.eq(0).astype(float).rolling(8, min_periods=8).mean()
    )
    result["weeks_since_first_sale"] = by_sku.cumcount() + 1
    result["target_week"] = result["week_start"] + pd.DateOffset(weeks=1)
    result["target_sales"] = sales.shift(-1).astype(float)
    week_of_year = result["target_week"].dt.isocalendar().week.astype(int)
    result["week_sin"] = np.sin(2 * np.pi * week_of_year / 52.18)
    result["week_cos"] = np.cos(2 * np.pi * week_of_year / 52.18)
    result["seasonal_52"] = sales.shift(51).astype(float)
    result["eligible_asof"] = (
        result["active_flag"].astype(bool) & result["weeks_since_first_sale"].ge(MIN_HISTORY_WEEKS)
    )
    return result
