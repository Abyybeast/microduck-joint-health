"""Threshold tuning on the tuning split (PLAN.md section 6).

A detector raises an alarm when any of its channels crosses that channel's threshold on
any joint, so a run is summed up by each channel's largest joint at every window
(:func:`channel_peaks`). Tuning starts every threshold just above the largest value the
channel reaches while the duck is healthy, then lowers one threshold at a time, only to
buy tuning detections, while the false alarms stay within the budget.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import detectors
from .evaluate import alarm_starts


@dataclass
class RunStats:
    """One run, as the tuning sees it."""

    run_id: str
    t: np.ndarray  # [s] end of each window
    peak: np.ndarray  # (windows, channels): largest joint of each channel's statistic
    onset_s: float | None
    fell_at_s: float | None
    kind: str


def channel_peaks(stats: dict, channels) -> np.ndarray:
    """``(windows, channels)``: the largest joint of each channel's statistic."""
    return np.stack([np.max(np.asarray(stats[c], dtype=float), axis=1) for c in channels], axis=1)


def _end(s: RunStats) -> float:
    return math.inf if s.fell_at_s is None else float(s.fell_at_s)


def _onset(s: RunStats) -> float:
    return math.inf if s.onset_s is None else float(s.onset_s)


def _healthy(s: RunStats) -> np.ndarray:
    return (s.t >= detectors.WARMUP_S) & (s.t < min(_onset(s), _end(s)))


def exposure_h(s: RunStats) -> float:
    """Hours over which false alarms are counted: from the warm-up to the onset or the fall."""
    end = min(float(s.t[-1]), _end(s), _onset(s))
    return max(end - detectors.WARMUP_S, 0.0) / 3600.0


def count(s: RunStats, thresholds) -> tuple:
    """False alarms and whether the fault was detected (None on a healthy run), as :func:`evaluate.score_run`."""
    on = (s.peak >= np.asarray(thresholds, dtype=float)).any(axis=1) & (s.t >= detectors.WARMUP_S)
    starts = alarm_starts(s.t, on)
    starts = starts[starts < _end(s)]
    onset = _onset(s)
    false_alarms = int(np.count_nonzero(starts < onset))
    detected = None if s.onset_s is None else bool(np.any(starts >= onset))
    return false_alarms, detected


def evaluate(runs, thresholds) -> tuple:
    """Total false alarms and detections over ``runs``."""
    false_alarms = detected = 0
    for s in runs:
        fa, found = count(s, thresholds)
        false_alarms += fa
        detected += bool(found)
    return false_alarms, detected


def tune(runs, channels, budget: int, floor: float = 1.0, lookahead: int = 8):
    """Thresholds for ``channels`` with at most ``budget`` false alarms over ``runs``.

    Returns the thresholds and the tuning result. ``floor`` is the lowest threshold a
    channel may get; ``lookahead`` how many candidate values per channel each step tries.
    """
    runs = list(runs)
    width = len(channels)
    thresholds = np.empty(width)
    for c in range(width):
        top = max((float(s.peak[_healthy(s), c].max()) for s in runs if _healthy(s).any()), default=0.0)
        thresholds[c] = max(np.nextafter(top, math.inf), floor)
    false_alarms, detected = evaluate(runs, thresholds)
    while True:
        best = None
        missed = [s for s in runs if s.onset_s is not None and not count(s, thresholds)[1]]
        for c in range(width):
            candidates = set()
            for s in missed:
                window = (s.t >= _onset(s)) & (s.t < _end(s))
                if window.any():
                    value = float(s.peak[window, c].max())
                    if floor <= value < thresholds[c]:
                        candidates.add(value)
            for value in sorted(candidates, reverse=True)[:lookahead]:
                trial = thresholds.copy()
                trial[c] = value
                fa, found = evaluate(runs, trial)
                if fa > budget or found <= detected:
                    continue
                key = ((found - detected) / (1 + max(fa - false_alarms, 0)), -(fa - false_alarms), value)
                if best is None or key > best[0]:
                    best = (key, c, value, fa, found)
        if best is None:
            break
        _, c, value, false_alarms, detected = best
        thresholds[c] = value
    hours = sum(exposure_h(s) for s in runs)
    faults = sum(s.onset_s is not None for s in runs)
    result = {"false_alarms": false_alarms, "detected": detected, "faults": faults, "exposure_h": hours,
              "false_alarms_per_hour": false_alarms / hours if hours > 0 else math.nan, "budget": budget}
    return {name: float(value) for name, value in zip(channels, thresholds)}, result
