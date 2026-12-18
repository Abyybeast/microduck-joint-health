"""Metrics and tables for the gate reports."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

TTL_HORIZON_S = 1800.0  # time-to-limit is scored while the truth is at most this far away
TTL_TAIL_S = 60  # a run that ends before 70 degC is continued with this many seconds of its last heat


def relative_difference(measured: float, reference: float) -> float:
    """``(measured - reference) / reference`` as a fraction."""
    if reference == 0:
        raise ValueError("reference must not be zero")
    return (measured - reference) / reference


def within_tolerance(measured: float, reference: float, tolerance: float) -> bool:
    """Whether ``measured`` is within ``tolerance`` (a fraction) of ``reference``."""
    # Rounded so that a value exactly on the limit is not lost to float error.
    return round(abs(relative_difference(measured, reference)), 12) <= tolerance


def markdown_table(headers, rows) -> str:
    """Render a GitHub-flavoured Markdown table. Cells are used as given."""
    width = len(headers)
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * width]
    for row in rows:
        if len(row) != width:
            raise ValueError(f"expected {width} columns, got {len(row)}: {row!r}")
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------- M3: detectors on whole runs


def alarm_starts(t, on) -> np.ndarray:
    """Times at which an alarm switches on (the first sample counts when it is already on)."""
    on = np.asarray(on, dtype=bool)
    rising = on & ~np.concatenate([[False], on[:-1]])
    return np.asarray(t, dtype=float)[rising]


@dataclass
class RunOutcome:
    """How one detector did on one run."""

    run_id: str
    split: str
    scenario: str
    detector: str
    kind: str  # "healthy" or the fault kind
    joint: str  # the faulty joint; "trunk" for an overload, "" for a healthy run
    severity: float
    onset_s: float
    false_alarms: int  # alarms that started after the warm-up and before the onset (or the fall)
    exposure_h: float  # the time those alarms were counted over
    detected: bool | None  # None for a healthy run
    detect_t: float
    delay_s: float
    joint_found: str
    joint_correct: bool | None  # None when there is no joint to find (healthy, overload)
    kind_found: str
    kind_correct: bool | None  # None when the detector does not name fault kinds
    confidence: float
    fell_at_s: float | None
    fell_first: bool  # the duck fell before the detector said anything

    def to_dict(self) -> dict:
        return asdict(self)


def score_run(spec, output, fell_at_s=None) -> RunOutcome:
    """Score a detector's output on run ``spec`` against the run's label.

    Only alarms before a fall count. Before the onset every alarm that starts is a false
    alarm; the first alarm that starts at or after the onset is the detection. An alarm
    that is already on at the onset is a false alarm and does not count as a detection.
    """
    from . import detectors

    t = np.asarray(output.t, dtype=float)
    starts = alarm_starts(t, output.any_alarm)
    end = float(t[-1])
    if fell_at_s is not None:
        starts = starts[starts < fell_at_s]
        end = min(end, float(fell_at_s))
    fault = spec.fault
    onset = math.inf if fault is None else float(fault.onset_s)
    false_alarms = int(np.count_nonzero((starts >= detectors.WARMUP_S) & (starts < onset)))
    exposure_h = max(min(end, onset) - detectors.WARMUP_S, 0.0) / 3600.0
    after = starts[starts >= onset]
    detected = None if fault is None else bool(after.size)
    detect_t = delay = confidence = math.nan
    joint_found = kind_found = ""
    joint_correct = kind_correct = None
    if detected:
        detect_t = float(after[0])
        delay = detect_t - onset
        k = int(np.flatnonzero(t == detect_t)[0])
        joint_found, kind_found = str(output.fault_joint[k]), str(output.fault_kind[k])
        confidence = float(np.max(output.confidence[k][output.alarm[k]]))
        if fault.joint is not None:
            joint_correct = joint_found == fault.joint
        if kind_found in detectors.FAULT_LABELS:
            kind_correct = kind_found == fault.kind
    return RunOutcome(
        run_id=spec.run_id, split=spec.split, scenario=spec.scenario, detector=output.detector,
        kind="healthy" if fault is None else fault.kind,
        joint="" if fault is None else (fault.joint or "trunk"),
        severity=math.nan if fault is None else float(fault.severity),
        onset_s=math.nan if fault is None else onset,
        false_alarms=false_alarms, exposure_h=exposure_h, detected=detected, detect_t=detect_t,
        delay_s=delay, joint_found=joint_found, joint_correct=joint_correct, kind_found=kind_found,
        kind_correct=kind_correct, confidence=confidence, fell_at_s=fell_at_s,
        fell_first=bool(fault is not None and fell_at_s is not None and not detected),
    )


def true_time_to_limit(spec, temps, heat_w, limit_c: float = 70.0) -> np.ndarray:
    """Seconds from each whole second until the true temperature reaches ``limit_c``.

    ``temps`` holds the true temperature at 0 s, 1 s, ... (one row more than ``heat_w``).
    A crossing inside the run is interpolated between seconds. When the run ends below
    the limit, the servo is continued on its own thermal node with the mean heat of the
    run's last :data:`TTL_TAIL_S` seconds (``inf`` when that heat never reaches the limit).
    """
    from . import dataset, thermal

    temps = np.asarray(temps, dtype=float)
    heat = np.asarray(heat_w, dtype=float)
    n = temps.shape[0] - 1
    params = dataset.true_thermal_params(spec)
    fault = spec.fault
    factor = np.ones(temps.shape[1])
    if fault is not None and fault.onset_s < n:
        factor = np.asarray(fault.resistance_factor(dataset.SERVO_JOINTS), dtype=float)
    tail = heat[-TTL_TAIL_S:].mean(axis=0)
    out = np.empty_like(temps)
    for j in range(temps.shape[1]):
        node = params[j].scaled(resistance=factor[j])
        node = type(node)(node.capacity_j_per_k, node.resistance_k_per_w, node.ambient_c, limit_c)
        column = temps[:, j]
        next_cross = n + thermal.time_to_limit_s(column[n], tail[j], node)
        for k in range(n, -1, -1):
            if column[k] >= limit_c:
                next_cross = float(k)
            elif k < n and column[k + 1] >= limit_c:
                next_cross = k + (limit_c - column[k]) / (column[k + 1] - column[k])
            out[k, j] = next_cross - k
    return out


def ttl_samples(output, truth, every_s: float = 10.0, horizon_s: float = TTL_HORIZON_S,
                until_s: float = math.inf) -> list[dict]:
    """Predicted against true time to limit, every ``every_s`` after the warm-up.

    Only joints whose true time to limit is at most ``horizon_s`` are sampled; nothing
    after ``until_s`` (a fall) is.
    """
    from . import detectors

    samples = []
    for k, t in enumerate(np.asarray(output.t, dtype=float)):
        if t < detectors.WARMUP_S or t >= until_s or (t % every_s) != 0:
            continue
        row = truth[int(round(t))]
        for j in np.flatnonzero(row <= horizon_s):
            samples.append({"t": float(t), "joint": output.joint_names[j], "truth_s": float(row[j]),
                            "predicted_s": float(output.time_to_limit_s[k, j])})
    return samples


def wilson_interval(successes: int, trials: int, z: float = 1.96):
    """95 % Wilson score interval of a proportion."""
    if trials == 0:
        return (math.nan, math.nan)
    p = successes / trials
    denominator = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denominator
    half = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denominator
    return (max(centre - half, 0.0), min(centre + half, 1.0))


def poisson_rate_interval(events: int, hours: float, level: float = 0.95):
    """Exact (Garwood) interval of a rate per hour."""
    from scipy.stats import chi2

    if hours <= 0:
        return (math.nan, math.nan)
    alpha = 1.0 - level
    low = 0.0 if events == 0 else chi2.ppf(alpha / 2, 2 * events) / 2
    high = chi2.ppf(1 - alpha / 2, 2 * events + 2) / 2
    return (low / hours, high / hours)


def _share(values):
    values = [v for v in values if v is not None]
    return (sum(values) / len(values)) if values else math.nan


def summarize(rows) -> dict:
    """Detection rate, false alarms per hour, delay and identification over a set of outcomes."""
    rows = list(rows)
    faults = [r for r in rows if r.kind != "healthy"]
    found = [r for r in faults if r.detected]
    events = sum(r.false_alarms for r in rows)
    hours = sum(r.exposure_h for r in rows)
    delays = np.array([r.delay_s for r in found])
    return {
        "runs": len(rows), "healthy": len(rows) - len(faults), "faults": len(faults),
        "detected": len(found),
        "detection_rate": len(found) / len(faults) if faults else math.nan,
        "detection_ci": wilson_interval(len(found), len(faults)),
        "false_alarms": events, "exposure_h": hours,
        "false_alarms_per_hour": events / hours if hours > 0 else math.nan,
        "false_alarms_per_hour_ci": poisson_rate_interval(events, hours),
        "median_delay_s": float(np.median(delays)) if delays.size else math.nan,
        "p90_delay_s": float(np.percentile(delays, 90)) if delays.size else math.nan,
        "joint_accuracy": _share([r.joint_correct for r in found]),
        "joint_checked": sum(r.joint_correct is not None for r in found),
        "kind_accuracy": _share([r.kind_correct for r in found]),
        "kind_checked": sum(r.kind_correct is not None for r in found),
        "fell_first": sum(r.fell_first for r in faults),
    }


def summarize_ttl(samples) -> dict:
    """Error of the predicted time to limit over the scored samples."""
    if not samples:
        return {"samples": 0, "given": 0, "median_abs_error_s": math.nan, "median_rel_error": math.nan,
                "share_late": math.nan}
    truth = np.array([s["truth_s"] for s in samples])
    predicted = np.array([s["predicted_s"] for s in samples])
    given = np.isfinite(predicted)
    error = predicted[given] - truth[given]
    relative = error / np.maximum(truth[given], 60.0)
    return {
        "samples": len(samples), "given": int(given.sum()),
        "median_abs_error_s": float(np.median(np.abs(error))) if error.size else math.nan,
        "median_rel_error": float(np.median(np.abs(relative))) if error.size else math.nan,
        # a prediction later than the truth by more than a fifth would warn too late
        "share_late": float(np.mean(relative > 0.2)) if error.size else math.nan,
        "share_none": float(1.0 - given.mean()),
    }
