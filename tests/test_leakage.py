from __future__ import annotations

import pandas as pd
import pytest

from stockpilot.features import MODEL_FEATURES, make_asof_features
from stockpilot.forecasting import ForecastConfig, freeze_cohort, timeline, origin_weeks


def panel_fixture(weeks=72):
    dates = pd.date_range("2020-01-06", periods=weeks, freq="W-MON")
    rows = []
    for sku, intermittent in [("12345", False), ("54321", True)]:
        for i, week in enumerate(dates):
            units = (0 if i % 5 in (0, 1) else 2) if intermittent else 4 + i % 3
            rows.append((sku, week, units, True))
    return pd.DataFrame(rows, columns=["sku_id", "week_start", "gross_sales_units", "active_flag"])


def test_future_sales_change_cannot_change_asof_features():
    base = panel_fixture()
    changed = base.copy()
    changed.loc[(changed["sku_id"] == "12345") & (changed["week_start"].ge("2020-07-06")), "gross_sales_units"] = 9000
    b = make_asof_features(base)
    c = make_asof_features(changed)
    cols = ["sku_id", "week_start", *MODEL_FEATURES[1:]]
    cutoff = pd.Timestamp("2020-06-29")
    pd.testing.assert_frame_equal(
        b.loc[b["week_start"].le(cutoff), cols].reset_index(drop=True),
        c.loc[c["week_start"].le(cutoff), cols].reset_index(drop=True),
    )
    # A label at the cutoff DOES change if a future target is changed;
    # that label is never supplied to predict at the cutoff.
    assert b.loc[(b["sku_id"] == "12345") & b["week_start"].eq(cutoff), "target_sales"].iloc[0] != c.loc[
        (c["sku_id"] == "12345") & c["week_start"].eq(cutoff), "target_sales"
    ].iloc[0]


def test_cohort_frozen_against_later_activity_and_holdout():
    base = panel_fixture()
    cfg = ForecastConfig(selection_weeks=32, holdout_weeks=8, high_volume_skus=1, intermittent_skus=1, iterations=20)
    weeks, selection, holdout = timeline(base, cfg)
    b = freeze_cohort(base.loc[base["week_start"].lt(holdout)], selection, cfg)
    changed = base.copy()
    changed.loc[changed["week_start"].gt(selection), "gross_sales_units"] = 1_000_000
    c = freeze_cohort(changed.loc[changed["week_start"].lt(holdout)], selection, cfg)
    pd.testing.assert_frame_equal(b, c)
    assert b.set_index("sku_id").loc["12345", "segment"] == "high_volume"
    assert b.set_index("sku_id").loc["54321", "segment"] == "intermittent"
    assert all(origin + pd.DateOffset(weeks=1) < holdout for origin in origin_weeks(weeks, cfg))


def test_gap_and_negative_sales_rejected():
    base = panel_fixture()
    with pytest.raises(ValueError, match="nonnegative"):
        negative = base.copy()
        negative.loc[0, "gross_sales_units"] = -1
        make_asof_features(negative)
    with pytest.raises(ValueError, match="contiguous"):
        make_asof_features(base.drop(index=[10]))
