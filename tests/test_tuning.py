"""Threshold tuning on the tuning split: false alarms within a budget, detections bought with it."""

import numpy as np
import pytest

from joint_health import detectors, tuning


def stats(peak, onset=None, fell=None, kind=None):
    peak = np.asarray(peak, dtype=float)
    t = np.arange(1, len(peak) + 1, dtype=float)
    kind = kind or ("healthy" if onset is None else "jam")
    return tuning.RunStats(run_id="r", t=t, peak=peak, onset_s=onset, fell_at_s=fell, kind=kind)


def test_count_finds_false_alarms_before_onset_and_the_detection_after():
    w = int(detectors.WARMUP_S)
    peak = np.zeros((w + 300, 2))
    peak[w + 20:w + 30, 0] = 5.0
    peak[w + 150:, 1] = 5.0
    s = stats(peak, onset=w + 100.0)
    assert tuning.count(s, np.array([4.0, 4.0])) == (1, True)
    assert tuning.count(s, np.array([6.0, 6.0])) == (0, False)


def test_count_ignores_the_warm_up_and_what_comes_after_a_fall():
    peak = np.zeros((300, 1))
    peak[5:10, 0] = 9.0  # warm-up
    peak[250:, 0] = 9.0  # after the fall
    assert tuning.count(stats(peak, fell=240.0), np.array([4.0])) == (0, None)


def test_exposure_runs_from_the_warm_up_to_the_onset_or_the_fall():
    assert tuning.exposure_h(stats(np.zeros((600, 1)))) == pytest.approx((600 - detectors.WARMUP_S) / 3600)
    w = detectors.WARMUP_S
    assert tuning.exposure_h(stats(np.zeros((600, 1)), onset=w + 170)) == pytest.approx(170 / 3600)
    assert tuning.exposure_h(stats(np.zeros((600, 1)), fell=w + 70)) == pytest.approx(70 / 3600)
    assert tuning.exposure_h(stats(np.zeros((600, 1)), fell=w - 10)) == 0.0


def _runs():
    healthy_a = np.zeros((600, 2))
    healthy_a[300:320, 0] = 3.0  # channel a peaks at 3.0 on a healthy run
    healthy_b = np.zeros((600, 2))
    healthy_b[100:130, 1] = 2.0  # channel b peaks at 2.0
    fault = np.zeros((600, 2))
    fault[250:, 0] = 2.9  # below channel a's healthy peak: only a false alarm buys it
    fault[260:, 1] = 2.6  # above channel b's healthy peak
    return [stats(healthy_a), stats(healthy_b), stats(fault, onset=200.0)]


def test_tune_with_no_budget_sits_above_every_healthy_peak():
    thresholds, result = tuning.tune(_runs(), ("a", "b"), budget=0)
    assert result["false_alarms"] == 0 and result["detected"] == 1
    assert thresholds["a"] > 3.0
    assert 2.0 < thresholds["b"] <= 2.6


def test_tune_spends_the_budget_only_where_it_buys_a_detection():
    runs = _runs()
    runs[2].peak[:, 1] = 0.0  # channel b no longer sees the fault
    thresholds, result = tuning.tune(runs, ("a", "b"), budget=1)
    assert result["false_alarms"] == 1 and result["detected"] == 1
    assert 2.0 < thresholds["b"]
    assert thresholds["a"] <= 2.9

    thresholds, result = tuning.tune(runs, ("a", "b"), budget=0)
    assert result["false_alarms"] == 0 and result["detected"] == 0
    assert thresholds["a"] > 3.0


def test_channel_peaks_take_the_largest_joint():
    stat = {"a": np.array([[1.0, 4.0], [2.0, 0.5]]), "b": np.array([[0.0, 0.1], [3.0, 0.2]])}
    np.testing.assert_array_equal(tuning.channel_peaks(stat, ("a", "b")), [[4.0, 0.1], [2.0, 3.0]])
