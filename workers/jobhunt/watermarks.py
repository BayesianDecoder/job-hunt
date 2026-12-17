"""Never miss a gap: every search reaches back to its own last successful run."""

from __future__ import annotations

import math
from datetime import datetime


def window_hours(
    last_success: datetime | None,
    now: datetime,
    *,
    normal: int,
    backfill: int,
    overlap: int = 1,
    max_hours: int = 168,
) -> int:
    """How far back this run must look.

    First run: the backfill (5 days). After that: the time since the last success plus an
    hour of overlap, never less than the normal window. A late or failed run is therefore
    covered by the next one automatically.
    """
    if last_success is None:
        return backfill
    gap = math.ceil((now - last_success).total_seconds() / 3600) + overlap
    return int(min(max(gap, normal), max(max_hours, backfill)))


def pause_hours(consecutive_failures: int) -> float:
    """Back off from a failing source: 0, then 1, 2, 4, 8 hours. Its window still covers the pause."""
    if consecutive_failures < 2:
        return 0.0
    return float(min(2 ** (consecutive_failures - 2), 8))
