"""Why the residual detector failed GATE 3: where its false alarms come from, and what each channel adds.

Usage:  python scripts/gate3_investigate.py [--workers N]

Reads results/m3/calibration.json, data/m3_split.json and the runs in runs/m3/ (features from
the cache that scripts/gate3_evaluate.py fills). Writes results/gate3/investigation.md and
investigation.json.

Everything here is diagnosis after the gate. The ablations below are run on the test split,
so none of them is a gate result: a variant chosen from them would need fresh test runs.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np

from joint_health import dataset, detectors, evaluate, pipeline, thermal

REPO = Path(__file__).resolve().parents[1]
SPLIT = REPO / "data" / "m3_split.json"
CALIBRATION = REPO / "results" / "m3" / "calibration.json"
OUT = REPO / "results" / "gate3"
NAMES = list(dataset.SERVO_JOINTS)


def residual_outcomes(runs, cal):
    det = detectors.ResidualDetector(cal)
    rows, events = [], []
    for run in runs:
        out = det.run(run.features)
        o = evaluate.score_run(run.spec, out, run.fell_at_s)
        rows.append(o)
        until = math.inf if run.fell_at_s is None else run.fell_at_s
        onset = math.inf if run.spec.fault is None else run.spec.fault.onset_s
        starts = evaluate.alarm_starts(out.t, out.any_alarm)
        for t0 in starts[(starts >= detectors.WARMUP_S) & (starts < min(until, onset))]:
            k = int(np.flatnonzero(out.t == t0)[0])
            events.append((run.spec.run_id, str(out.fault_joint[k])))
    return rows, events


def unit_excess_k(spec, heat_w, j) -> float:
    """Steady extra temperature of a healthy unit over a nominal one at this run's mean heat [K]:
    mean heat after warm-up x nominal R_th x (the unit's R_th factor - 1)."""
    heat = float(np.mean(heat_w[int(detectors.WARMUP_S):, j]))
    return heat * thermal.ThermalParams().resistance_k_per_w * (spec.resistance_unit[j] - 1.0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workers", type=int)
    args = ap.parse_args(argv)
    cal = detectors.Calibration.load(CALIBRATION)
    specs = dataset.load_split(SPLIT)
    test = [s for s in specs if s.split == "test"]
    runs = pipeline.load_runs(test, workers=args.workers)

    # 1. the false alarms of the calibrated detector, by run and joint
    rows, events = residual_outcomes(runs, cal)
    base = evaluate.summarize(rows)
    by_pair = Counter(events)

    # 2. the thermal channel on healthy stretches, tuning vs test: its level (statistic / threshold)
    #    per unit, how long it sits near the threshold, and how often it crosses it
    det = detectors.ResidualDetector(cal)
    tuning_runs = pipeline.load_runs([s for s in specs if s.split == "tuning"], workers=args.workers)

    def thermal_units(split_runs):
        units = []
        for run in split_runs:
            f = pipeline.healthy_stretch(run)
            if f is None:
                continue
            level = det.channel_stats(f)["thermal"] / cal.thresholds["thermal"]
            keep = f.t >= detectors.WARMUP_S
            heat = run.heat_w[: len(f.t)]
            for j in range(len(NAMES)):
                x = level[keep, j]
                on = x >= 1.0
                units.append({"run_id": run.spec.run_id, "joint": NAMES[j], "max": float(x.max()),
                              "s_near": int(np.count_nonzero(x >= 0.9)), "crossings": int(np.count_nonzero(on[1:] & ~on[:-1]) + on[0]),
                              "r_unit": run.spec.resistance_unit[j], "c_unit": run.spec.capacity_unit[j],
                              "excess_k": unit_excess_k(run.spec, heat, j)})
        units.sort(key=lambda u: -u["max"])
        return units
    tune_units, test_units = thermal_units(tuning_runs), thermal_units(runs)

    def unit_stats(units):
        return {"units": len(units), "max_ge_1": sum(u["max"] >= 1.0 for u in units),
                "near_120s": sum(u["s_near"] >= 120 for u in units), "top": units[:5]}
    tune_t, test_t = unit_stats(tune_units), unit_stats(test_units)

    # 3. ablations: the residual detector with one channel switched off (threshold infinite)
    ablations = []
    for channel in ("none",) + detectors.RESIDUAL_CHANNELS:
        thresholds = dict(cal.thresholds)
        if channel != "none":
            thresholds[channel] = math.inf
        r, ev = residual_outcomes(runs, replace(cal, thresholds=thresholds))
        s = evaluate.summarize(r)
        ablations.append({"off": channel, "detected": s["detected"], "faults": s["faults"],
                          "false_alarms": s["false_alarms"], "per_hour": s["false_alarms_per_hour"],
                          "runs_with_false_alarms": len({run_id for run_id, _ in ev})})

    summary = {"false_alarms": base["false_alarms"], "exposure_h": base["exposure_h"],
               "per_hour": base["false_alarms_per_hour"],
               "pairs": [{"run_id": r, "joint": j, "alarms": n} for (r, j), n in by_pair.most_common()],
               "thermal_healthy": {"tuning": tune_t, "test": test_t}, "ablations": ablations}
    (OUT / "investigation.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")

    pair_rows = [[r, j, n] for (r, j), n in by_pair.most_common()]
    abl_rows = [[a["off"], f"{a['detected']}/{a['faults']}", a["false_alarms"], f"{a['per_hour']:.2f}",
                 a["runs_with_false_alarms"]] for a in ablations]
    def unit_rows(units):
        return [[u["run_id"], u["joint"], f"{u['max']:.2f}", u["s_near"], u["crossings"],
                 f"{u['r_unit']:.3f}", f"{u['c_unit']:.3f}", f"{u['excess_k']:.2f}"] for u in units]
    unit_head = ["Run", "Joint", "Max level", "s at >= 0.9", "Crossings of 1", "R_th factor", "C factor",
                 "Steady excess [K]"]
    worst_test = test_units[0]
    lines = [
        "# GATE 3 investigation: why the residual detector failed", "",
        "Diagnosis after the gate. The ablations are run on the test split, so they are not gate results: "
        "a variant picked from them needs fresh test runs before it can be called better.", "",
        "## Where the false alarms come from", "",
        f"{base['false_alarms']} false alarms in {base['exposure_h']:.1f} h ({base['false_alarms_per_hour']:.2f}/h), "
        f"from {len(by_pair)} run and joint pairs. A false alarm counts each time the alarm switches on before "
        "the onset, so one marginal signal that crosses its threshold again and again counts many times.", "",
        evaluate.markdown_table(["Run", "Joint", "False alarms"], pair_rows), "",
        "## The thermal channel on healthy servos, tuning vs test", "",
        "The thermal channel compares each servo with the nominal thermal model (R_th 24 K/W). Healthy units "
        "differ by a factor 0.85 to 1.15 on R_th and C (an estimate, docs/m3_design.md). Steady excess: the "
        "mean heat of the joint x 24 K/W x (R_th factor - 1), how much warmer the unit runs than a nominal one "
        "with nothing wrong with it. Level: the channel statistic over its threshold, alarm at 1.", "",
        f"- Tuning: {tune_t['units']} healthy unit stretches, {tune_t['max_ge_1']} reach level 1, "
        f"{tune_t['near_120s']} spend 120 s or more at 0.9 or above.",
        f"- Test: {test_t['units']}, {test_t['max_ge_1']} reach level 1, {test_t['near_120s']} spend 120 s or more "
        "at 0.9 or above.", "",
        "Highest in tuning:", "", evaluate.markdown_table(unit_head, unit_rows(tune_units[:5])), "",
        "Highest in test:", "", evaluate.markdown_table(unit_head, unit_rows(test_units[:5])), "",
        f"The worst test unit ({worst_test['run_id']}, {worst_test['joint']}) sits at its threshold for "
        f"{worst_test['s_near']} s and crosses it {worst_test['crossings']} times. "
        + ("The tuning runs held no healthy unit that high, so the threshold was set without one."
           if worst_test["max"] > tune_units[0]["max"] else
           "The tuning runs held units as high, so this is not a unit the tuning never saw: the threshold "
           "sits inside the healthy spread, and a unit that stays near it toggles the alarm."), "",
        (lambda u: f"The steady excess does not explain it alone: the warmest tuning unit "
                   f"({u['run_id']}, {u['joint']}, {u['excess_k']:.2f} K above nominal) peaks at level "
                   f"{u['max']:.2f}. The channel counts only heat above what the current explains, in units of "
                   f"the healthy spread of each scenario and joint (detectors.py), so the same excess weighs "
                   f"differently from one scenario to another. Why this one unit sits so high is not settled here.")(
            max(tune_units, key=lambda u: u["excess_k"])), "",
        "## Each channel switched off in turn (test split, post hoc)", "",
        evaluate.markdown_table(["Channel off", "Faults detected", "False alarms", "Per hour",
                                 "Runs with false alarms"], abl_rows), "",
        "## What this points to (not tested)", "",
        "- Learn each servo's own R_th and C during a commissioning run, instead of the nominal values. A "
        "real duck can do this once, standing, from its own temperature and current logs.",
        "- Hold an alarm on until the level stays below the quiet share for a set time, so a marginal "
        "signal raises one alarm, not many.",
        "- Either change needs new test runs (seeds the split has not used) before any claim.", "",
        "Made by `scripts/gate3_investigate.py` from `investigation.json` in this folder.", "",
    ]
    (OUT / "investigation.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
