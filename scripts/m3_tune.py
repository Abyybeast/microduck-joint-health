"""Tune the symmetry and residual detectors on the tuning split only.

Usage:  python scripts/m3_tune.py [--workers N]

Writes results/m3/calibration.json (what the detectors read on the test split) and
results/m3/tuning.md. No test run is opened.

How:
1. Healthy statistics per scenario come from the healthy stretches of the tuning runs:
   healthy runs, and fault runs up to their onset.
2. Each tuning run is scored with a calibration fitted without it (leave one run out),
   so the thresholds see each unit the way the test split will: as one not fitted on.
3. Thresholds start just above every healthy value and are lowered only to buy tuning
   detections, while the tuning false alarms stay within TUNING_FALSE_ALARMS_PER_HOUR.
4. The confidence of each fault label is the share of tuning detections with that label
   that were right.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from joint_health import dataset, detectors, evaluate, pipeline, tuning

REPO = Path(__file__).resolve().parents[1]
SPLIT = REPO / "data" / "m3_split.json"
OUT = REPO / "results" / "m3"
#: fixed before tuning: stays under the 0.5/h of the GATE 3 criterion with room for test units
TUNING_FALSE_ALARMS_PER_HOUR = 0.3


def run_stats(run, detector) -> tuning.RunStats:
    fault = run.spec.fault
    return tuning.RunStats(
        run_id=run.spec.run_id, t=run.features.t,
        peak=tuning.channel_peaks(detector.channel_stats(run.features), detector.channels),
        onset_s=None if fault is None else float(fault.onset_s), fell_at_s=run.fell_at_s,
        kind="healthy" if fault is None else fault.kind)


def label_precision(outcomes) -> dict:
    """Per fault label: the share of tuning detections with that label whose kind was right."""
    named, right = Counter(), Counter()
    for o in outcomes:
        if o.detected and o.kind_found in detectors.FAULT_LABELS:
            named[o.kind_found] += 1
            right[o.kind_found] += o.kind_correct
    return {label: right[label] / named[label] for label in named}


def fmt(value, digits=2):
    return "–" if value is None or (isinstance(value, float) and math.isnan(value)) else f"{value:.{digits}f}"


def by_kind_table(outcomes_by_detector) -> str:
    rows = []
    kinds = ("healthy",) + faults_kinds()
    for name, outcomes in outcomes_by_detector.items():
        for kind in kinds:
            group = [o for o in outcomes if o.kind == kind]
            s = evaluate.summarize(group)
            rows.append([name, kind, s["runs"], f"{s['detected']}/{s['faults']}" if kind != "healthy" else "–",
                         s["false_alarms"], fmt(s["false_alarms_per_hour"]), fmt(s["median_delay_s"], 0),
                         fmt(s["joint_accuracy"]), fmt(s["kind_accuracy"])])
    return evaluate.markdown_table(
        ["Detector", "Kind", "Runs", "Detected", "False alarms", "Per hour", "Median delay [s]",
         "Joint right", "Kind right"], rows)


def faults_kinds():
    from joint_health import faults
    return faults.KINDS


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int)
    args = parser.parse_args(argv)
    started = time.perf_counter()

    specs = [s for s in dataset.load_split(SPLIT) if s.split == "tuning"]
    runs = pipeline.load_runs(specs, workers=args.workers)
    print(f"loaded {len(runs)} tuning runs ({time.perf_counter() - started:.0f} s)", flush=True)
    kalman = dict(detectors.DEFAULT_KALMAN)
    loo = pipeline.leave_one_out(runs, kalman)
    print(f"leave-one-out calibrations ({time.perf_counter() - started:.0f} s)", flush=True)

    residual_stats = [run_stats(r, detectors.ResidualDetector(loo[r.spec.run_id])) for r in runs]
    symmetry_stats = [run_stats(r, detectors.SymmetryDetector(loo[r.spec.run_id])) for r in runs]
    hours = sum(tuning.exposure_h(s) for s in residual_stats)
    budget = int(math.floor(TUNING_FALSE_ALARMS_PER_HOUR * hours))
    res_thresholds, res_result = tuning.tune(residual_stats, detectors.RESIDUAL_CHANNELS, budget)
    sym_thresholds, sym_result = tuning.tune(symmetry_stats, ("symmetry",), budget)
    print(f"tuned: residual {res_result}, symmetry {sym_result} ({time.perf_counter() - started:.0f} s)",
          flush=True)

    thresholds = dict(detectors.DEFAULT_THRESHOLDS, **res_thresholds, **sym_thresholds)
    outcomes = defaultdict(list)
    for run in runs:
        cal = loo[run.spec.run_id]
        cal.thresholds = thresholds
        for detector in (detectors.BaselineDetector(), detectors.SymmetryDetector(cal),
                         detectors.ResidualDetector(cal)):
            outcomes[detector.name].append(evaluate.score_run(run.spec, detector.run(run.features), run.fell_at_s))
    precision = label_precision(outcomes["residual"])

    final = pipeline.fit_all(runs, kalman)
    final.thresholds = thresholds
    final.label_precision = precision
    final.notes = {
        "fitted_on": "tuning split only: healthy runs and fault runs up to their onset",
        "tuning_runs": len(runs),
        "false_alarm_budget": {"per_hour": TUNING_FALSE_ALARMS_PER_HOUR, "exposure_h": hours, "episodes": budget},
        "residual_tuning": res_result, "symmetry_tuning": sym_result,
        "thresholds_from": "leave-one-run-out scores of the tuning runs",
        "label_precision_from": "residual detections on the tuning runs (leave one run out)",
    }
    path = final.save(OUT / "calibration.json")

    lines = [
        "# M3 tuning (tuning split only)", "",
        f"{len(runs)} tuning runs, {hours:.2f} h of healthy exposure after the {detectors.WARMUP_S:.0f} s warm-up. "
        f"False alarm budget fixed before tuning: {TUNING_FALSE_ALARMS_PER_HOUR} per hour, "
        f"{budget} alarms. Every run scored with a calibration fitted without it.", "",
        "## Thresholds", "",
        evaluate.markdown_table(["Channel", "Threshold"],
                                [[k, fmt(v, 3)] for k, v in thresholds.items()]), "",
        "## Label confidence (residual)", "",
        evaluate.markdown_table(["Label", "Right share"], [[k, fmt(v)] for k, v in precision.items()]), "",
        "## Tuning result by fault kind", "",
        by_kind_table(outcomes), "",
        f"Calibration: `{path.relative_to(REPO).as_posix()}`. Made by `scripts/m3_tune.py`.", "",
    ]
    (OUT / "tuning.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    summary = {name: evaluate.summarize(group) for name, group in outcomes.items()}
    (OUT / "tuning_summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8",
                                             newline="\n")
    print("\n".join(lines))
    print(f"done in {time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
