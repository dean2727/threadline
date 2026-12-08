"""Measures of how your days actually go, from the log. Pure."""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from datetime import datetime
from statistics import median

DEFAULT_SWITCH_MIN = 5


def switch_minutes(trail: Iterable[tuple[datetime, str]], *, window_min: int = 45, samples: int = 8) -> int:
    """Minutes it takes you to get going again after moving to another thread:
    the typical gap before a prompt that switches thread, less the typical gap
    between prompts in the same thread. Gaps longer than ``window_min`` are
    breaks, not switches. Too few switches: the default."""
    pts = list(trail)
    switch, stay = [], []
    for (a_at, a), (b_at, b) in itertools.pairwise(pts):
        gap = (b_at - a_at).total_seconds() / 60
        if gap <= 0 or gap > window_min:
            continue
        (stay if a == b else switch).append(gap)
    if len(switch) < samples or len(stay) < samples:
        return DEFAULT_SWITCH_MIN
    return max(2, min(20, round(median(switch) - median(stay))))


def calibration(pairs: Iterable[tuple[int, int]], *, samples: int = 3) -> float:
    """How your finished blocks ran against their estimates: the median of
    actual over planned minutes, kept within reason. Too few blocks: 1."""
    ratios = [actual / planned for planned, actual in pairs if planned > 0 and actual > 0]
    if len(ratios) < samples:
        return 1.0
    return round(max(0.7, min(1.6, median(ratios))), 2)


def opportunity_bar(labels: Iterable[tuple[str, bool]], *, min_labels: int = 5, floor: float = 0.4) -> str:
    """The lowest ranked value that still counts as worth reasoning through.

    From your labels: if readings ranked "medium" were worth it less than
    ``floor`` of the time (over at least ``min_labels`` labels), only "high"
    counts from now on. Your labels raise the bar; they never lower it below
    medium, since low-ranked readings aren't offered for labelling."""
    medium = [worth for value, worth in labels if value == "medium"]
    if len(medium) >= min_labels and sum(medium) / len(medium) < floor:
        return "high"
    return "medium"


def estimate_ratio(pairs: Iterable[tuple[int, int]], *, min_pairs: int = 3) -> float:
    """How you correct sized-from-the-code estimates: the median of your
    estimate over the proposed one, clamped to 0.6..2.0. 1.0 until there are
    enough corrections."""
    ratios = [mine / proposed for proposed, mine in pairs if proposed > 0 and mine > 0]
    if len(ratios) < min_pairs:
        return 1.0
    return round(min(2.0, max(0.6, median(ratios))), 2)
