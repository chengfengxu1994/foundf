from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from benchmarks.run_benchmark import synthetic_prices
from benchmarks.walk_forward import qlib_rolling_segments, run_walk_forward
from foundf.validation import assert_walk_forward_order, purged_embargoed_split


def test_purge_and_embargo_exclude_label_overlap_and_future_boundary():
    dates = pd.bdate_range("2024-01-01", periods=10)
    split = purged_embargoed_split(
        dates, "2024-01-04", "2024-01-08",
        label_horizon_sessions=1, embargo_sessions=1,
    )
    assert split.train.tolist() == [0, 1, 7, 8]
    assert split.test.tolist() == [3, 4, 5]
    with pytest.raises(ValueError, match="reach or cross"):
        assert_walk_forward_order(dates, split)


def test_walk_forward_order_accepts_strictly_prior_training():
    dates = pd.bdate_range("2024-01-01", periods=5)
    split = purged_embargoed_split(dates, "2024-01-04", "2024-01-05", embargo_sessions=1)
    assert split.train.tolist() == [0, 1, 2]
    assert_walk_forward_order(dates, split)


def test_invalid_time_splits_fail_closed():
    dates = pd.bdate_range("2024-01-01", periods=3)
    with pytest.raises(ValueError, match="no observations"):
        purged_embargoed_split(dates, "2020-01-01", "2020-01-02")
    with pytest.raises(ValueError, match="after test_end"):
        purged_embargoed_split(dates, "2024-01-03", "2024-01-02")
    with pytest.raises(ValueError, match="no training observations"):
        purged_embargoed_split(dates, "2024-01-01", "2024-01-03")


def test_qlib_rollinggen_uses_explicit_calendar():
    pytest.importorskip("qlib")
    output = qlib_rolling_segments("2022-01-01", "2023-12-31", step_days=90)
    assert len(output) > 1
    first = output[0]["dataset"]["kwargs"]["segments"]
    assert first["train"][0].isoformat().startswith("2022-01-01")
    assert first["test"][0].isoformat().startswith("2023-01-01")


def test_walk_forward_engine_and_qlib_protocol_execute():
    pytest.importorskip("qlib")
    open_prices, close_prices = synthetic_prices(2, 400)
    result = run_walk_forward(open_prices, close_prices)
    assert result["status"] == "OK"
    assert result["foundf_windows"] > 0
    assert result["qlib_rollinggen"]["task_count"] > 0
    assert result["research_only"] is True
    assert result["automatic_trade_allowed"] is False


def test_label_horizon_purges_overlap_and_incomplete_training_labels():
    dates = pd.bdate_range("2024-01-01", periods=10)
    split = purged_embargoed_split(
        dates, "2024-01-04", "2024-01-08", label_horizon_sessions=2,
    )
    assert split.train.tolist() == [0, 6, 7]
    without_horizon = purged_embargoed_split(
        dates, "2024-01-04", "2024-01-08", embargo_sessions=1,
    )
    assert without_horizon.train.tolist() == [0, 1, 2, 7, 8, 9]


def test_time_split_rejects_invalid_horizons_and_mixed_timezones():
    dates = pd.bdate_range("2024-01-01", periods=5)
    with pytest.raises(ValueError, match="non-negative integers"):
        purged_embargoed_split(dates, "2024-01-03", "2024-01-04", label_horizon_sessions=True)
    with pytest.raises(ValueError, match="compatible timezones"):
        purged_embargoed_split(
            dates.tz_localize("UTC"), "2024-01-03", "2024-01-04",
        )
