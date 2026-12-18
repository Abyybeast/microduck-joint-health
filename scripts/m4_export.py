"""Export test runs for the M4 replay page (site/).

Usage:  python scripts/m4_export.py [--out site]

Which runs, fixed before looking at any result: from the test split's walking runs, the
first healthy run, and for each fault kind the most severe run (ties: the lowest run id).
Most severe is the highest severity number, except for a jam, whose number is the free
travel left each way: there the smallest. Walking, because PLAN.md section 6 names it and
all three detectors are on there. Added after GATE 3, so the page shows where the residual
detector fails: the healthy test run (any scenario) with the most residual false alarms in
results/gate3/runs.csv (ties: the lowest run id).

What each run file holds, one value per second (the detectors' 1 s windows):
- what the robot sees: temperature as read (1 degC steps), supply current (1 s mean);
- the simulation's true temperature, marked as such: no detector reads it;
- the residual detector's channel levels per joint (1 = that channel's alarm threshold);
- per detector and joint: health score, alarm, likely fault, confidence, time to 70 degC;
- every alarm start, with the channel behind it.

Also copies the shared figure files from src/joint_health/web into site/vendor, so the
page has one source for its plotting code and works when served from site/ alone.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np

from joint_health import dataset, detectors, evaluate, faults, pipeline

REPO = Path(__file__).resolve().parents[1]
SPLIT = REPO / "data" / "m3_split.json"
CALIBRATION = REPO / "results" / "m3" / "calibration.json"
GATE3_RUNS = REPO / "results" / "gate3" / "runs.csv"
WEB = REPO / "src" / "joint_health" / "web"
VENDOR_FILES = ("plot.js", "figure.css")
SCENARIO = "walk"
DETECTORS = ("residual", "symmetry", "baseline")
LABEL = "Simulation. Thermal parameters are assumed, not measured."


def pick_runs(specs) -> list:
    """The replay runs, by the fixed rule in the module docstring."""
    walk = sorted((s for s in specs if s.split == "test" and s.scenario == SCENARIO), key=lambda s: s.run_id)
    chosen = [next(s for s in walk if s.fault is None)]
    for kind in detectors.FAULT_LABELS:
        runs = [s for s in walk if s.fault is not None and s.fault.kind == kind]
        if runs:
            worst = (min if kind == "jam" else max)(s.fault.severity for s in runs)
            chosen.append(next(s for s in runs if s.fault.severity == worst))
    if GATE3_RUNS.exists():
        with open(GATE3_RUNS, newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if r["detector"] == "residual" and r["kind"] == "healthy"]
        rows.sort(key=lambda r: (-int(r["false_alarms"]), r["run_id"]))
        if rows and int(rows[0]["false_alarms"]) > 0:
            chosen.append(next(s for s in specs if s.run_id == rows[0]["run_id"]))
    return chosen


def rounded(a, digits=2):
    """Nested lists with NaN and inf as None (JSON has neither); whole numbers when digits is 0."""
    a = np.asarray(a, dtype=float)
    finite = np.isfinite(a)
    out = np.round(np.where(finite, a, 0.0), digits)
    out = (out.astype(np.int64) if digits == 0 else out).astype(object)
    out[~finite] = None
    return out.tolist()


#: likely-fault codes in the export: index into this list ("" = no alarm)
LABELS = ("",) + detectors.FAULT_LABELS + ("overheating", "asymmetry")


def label_codes(likely):
    return np.vectorize(lambda s: LABELS.index(s) if s in LABELS else len(LABELS))(likely).astype(int).tolist()


def describe(spec) -> str:
    """The run's name in the selector; the scenario is named when it is not walking."""
    if spec.fault is None:
        text = "Healthy"
    else:
        f = spec.fault
        where = "on the trunk" if f.joint is None else f.joint.replace("_", " ")
        text = f"{f.kind.replace('_', ' ').capitalize()} {where}: {f.severity:g} {faults.SEVERITY_UNIT[f.kind]}"
    return text if spec.scenario == SCENARIO else f"{text} ({spec.scenario.replace('_', ' ')})"


def export_run(run, cal) -> dict:
    f = run.features
    names = list(f.joint_names)
    objects = {"baseline": detectors.BaselineDetector(), "symmetry": detectors.SymmetryDetector(cal),
               "residual": detectors.ResidualDetector(cal)}
    outs = {name: det.run(f) for name, det in objects.items()}
    stats = objects["residual"].channel_stats(f)
    levels = {c: stats[c] / cal.thresholds[c] for c in detectors.RESIDUAL_CHANNELS}
    until = math.inf if run.fell_at_s is None else run.fell_at_s
    onset = math.inf if run.spec.fault is None else run.spec.fault.onset_s
    sym = objects["symmetry"].channel_stats(f)["symmetry"] / cal.thresholds["symmetry"]
    symmetry_on = run.spec.scenario in detectors.SYMMETRY_SCENARIOS
    if not symmetry_on:  # the detector is off here: no level, rather than a level of 0
        sym = np.full_like(sym, np.nan)

    alarms = []
    for name, out in outs.items():
        starts = evaluate.alarm_starts(out.t, out.any_alarm)
        for t0 in starts[starts < until]:
            k = int(np.flatnonzero(out.t == t0)[0])
            blamed = str(out.fault_joint[k])
            j = names.index(blamed) if blamed in names else int(np.argmin(out.score[k]))
            if name == "residual":
                channel = max(detectors.RESIDUAL_CHANNELS, key=lambda c: levels[c][k, j])
                behind = {c: round(float(levels[c][k, j]), 2) for c in detectors.RESIDUAL_CHANNELS}
            elif name == "symmetry":
                channel, behind = "left/right ratio", {"symmetry": round(float(sym[k, j]), 2)}
            else:
                channel, behind = "temperature", {"temp_c": float(f.temp_c[k, j])}
            alarms.append({"t": float(t0), "detector": name, "joint": blamed, "score_joint": names[j],
                           "label": str(out.fault_kind[k]), "confidence": round(float(out.confidence[k, j]), 2),
                           "channel": channel, "levels": behind, "after_onset": bool(t0 >= onset)})
    alarms.sort(key=lambda a: (a["t"], DETECTORS.index(a["detector"])))

    fault = run.spec.fault
    return {
        "run_id": run.spec.run_id, "scenario": run.spec.scenario, "title": describe(run.spec),
        "fault": None if fault is None else {"kind": fault.kind, "joint": fault.joint, "severity": fault.severity,
                                             "unit": faults.SEVERITY_UNIT[fault.kind], "onset_s": fault.onset_s},
        "ambient_c": round(run.spec.ambient_c, 1), "fell_at_s": run.fell_at_s,
        "joints": names, "t": rounded(f.t, 1),
        "seen": {"temp_c": rounded(f.temp_c, 0), "current_ma": rounded(1000.0 * f.current_a, 0)},
        # the simulation's own temperature, one value per window end; no detector reads it
        "true_temp_c": rounded(run.true_temps[np.clip(np.round(f.t).astype(int), 0, len(run.true_temps) - 1)], 1),
        "residual_levels": {c: rounded(levels[c], 1) for c in detectors.RESIDUAL_CHANNELS},
        "symmetry_level": rounded(sym, 1), "symmetry_on": symmetry_on,
        "detectors": {name: {"score": rounded(out.score, 0), "alarm": out.alarm.astype(int).tolist(),
                             "likely_fault": label_codes(out.likely_fault),
                             "confidence": rounded(out.confidence, 2),
                             # symmetry's time to limit is the baseline's straight line: not repeated.
                             # -1: never at the present heat; null: not enough data yet
                             "ttl_s": None if name == "symmetry" else
                             rounded(np.where(np.isposinf(out.time_to_limit_s), -1.0, out.time_to_limit_s), 0)}
                      for name, out in outs.items()},
        "alarms": alarms,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=REPO / "site")
    args = ap.parse_args(argv)
    cal = detectors.Calibration.load(CALIBRATION)
    specs = pick_runs(dataset.load_split(SPLIT))
    data_dir = args.out / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    index = []
    for spec in specs:
        run = pipeline.load_run(spec)
        doc = export_run(run, cal)
        path = data_dir / f"{spec.run_id}.json"
        path.write_text(json.dumps(doc, separators=(",", ":"), allow_nan=False), encoding="utf-8", newline="\n")
        index.append({"run_id": spec.run_id, "title": doc["title"], "file": f"data/{path.name}",
                      "fault": doc["fault"], "fell_at_s": doc["fell_at_s"]})
        print(f"{spec.run_id}: {doc['title']}, {len(doc['alarms'])} alarm starts, {path.stat().st_size / 1e3:.0f} kB")
    written = {Path(e["file"]).name for e in index} | {"index.json"}
    for stale in data_dir.glob("*.json"):  # runs an earlier export picked
        if stale.name not in written:
            stale.unlink()
    meta = {"label": LABEL, "runs": index,
            "thresholds": cal.thresholds, "label_precision": cal.label_precision,
            "warmup_s": detectors.WARMUP_S, "baseline_alarm_c": detectors.BASELINE_ALARM_C,
            "limit_c": detectors.LIMIT_C, "channels": list(detectors.RESIDUAL_CHANNELS), "labels": list(LABELS)}
    (data_dir / "index.json").write_text(json.dumps(meta, indent=1), encoding="utf-8", newline="\n")
    vendor = args.out / "vendor"
    vendor.mkdir(exist_ok=True)
    for name in VENDOR_FILES:
        shutil.copyfile(WEB / name, vendor / name)
    print(f"wrote {len(index)} runs to {data_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
