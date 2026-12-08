"""Time-series validation boundaries with explicit purge and embargo semantics."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SplitIndices:
    train: np.ndarray
    test: np.ndarray


def purged_embargoed_split(
    dates: pd.DatetimeIndex,
    test_start: str,
    test_end: str,
    *,
    label_horizon_sessions: int = 0,
    embargo_sessions: int = 0,
) -> SplitIndices:
    """Split observations without allowing training labels to enter the test interval.

    A training sample at index ``i`` has label end ``i + label_horizon_sessions``.
    Samples with incomplete labels are excluded. Embargo applies only after the
    test interval; it is not a substitute for purging overlapping labels.
    """
    if not isinstance(dates, pd.DatetimeIndex) or len(dates) == 0:
        raise ValueError("a non-empty DatetimeIndex is required")
    if not dates.is_monotonic_increasing or not dates.is_unique:
        raise ValueError("dates must be strictly increasing and unique")
    if (
        isinstance(label_horizon_sessions, bool)
        or not isinstance(label_horizon_sessions, int)
        or label_horizon_sessions < 0
        or isinstance(embargo_sessions, bool)
        or not isinstance(embargo_sessions, int)
        or embargo_sessions < 0
    ):
        raise ValueError("label horizon and embargo must be non-negative integers")
    start = pd.Timestamp(test_start)
    end = pd.Timestamp(test_end)
    if start > end:
        raise ValueError("test_start must not be after test_end")
    try:
        test_mask = (dates >= start) & (dates <= end)
    except TypeError as exc:
        raise ValueError("test boundaries and dates must use compatible timezones") from exc
    if not test_mask.any():
        raise ValueError("test interval has no observations")
    indices = np.arange(len(dates))
    first_test = int(np.flatnonzero(test_mask)[0])
    last_test = int(np.flatnonzero(test_mask)[-1])
    label_ends = indices + label_horizon_sessions
    train_mask = ~test_mask & (label_ends < len(dates))
    train_mask &= (
        ((indices < first_test) & (label_ends < first_test))
        | (indices > last_test)
    )
    if embargo_sessions:
        embargo_end = min(len(dates), last_test + embargo_sessions + 1)
        train_mask[last_test + 1:embargo_end] = False
    if not train_mask.any():
        raise ValueError("purge and embargo leave no training observations")
    return SplitIndices(train=np.flatnonzero(train_mask), test=np.flatnonzero(test_mask))


def assert_walk_forward_order(dates: pd.DatetimeIndex, split: SplitIndices) -> None:
    if len(split.train) == 0 or len(split.test) == 0:
        raise ValueError("train and test must be non-empty")
    if dates[split.train.max()] >= dates[split.test.min()]:
        raise ValueError("training observations reach or cross the test boundary")
