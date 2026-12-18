"""GATE 3: the three detectors on the test split, with the calibration tuned on the tuning split.

Usage:  python scripts/gate3_evaluate.py [--noise-scale 1.0] [--out DIR] [--workers N]

Reads results/m3/calibration.json (from scripts/m3_tune.py) and the test runs in runs/m3/.
Writes report.md, summary.json, runs.csv, ttl.csv and gate3.png to results/gate3/ (or DIR).
``--noise-scale 2`` reads the same test runs with twice the sensor noise of the estimate,
calibration unchanged: how much the result rests on the noise estimate.

The criterion was fixed in docs/m3_design.md before any test run was opened: the residual
detector beats the baseline when it detects more test faults at a false alarm rate no
higher than the baseline's, or below 0.5 per hour.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from joint_health import dataset, detectors, evaluate, faults, pipeline, sensors

REPO = Path(__file__).resolve().parents[1]
SPLIT = REPO / "data" / "m3_split.json"
CALIBRATION = REPO / "results" / "m3" / "calibration.json"
CRITERION_FALSE_ALARMS_PER_HOUR = 0.5
DETECTORS = ("baseline", "symmetry", "residual")
# MATLAB ColorOrder 1, 2 and 4 (3, the yellow, is under 3:1 on white); checked with the dataviz validator
COLORS = {"baseline": "#0072BD", "symmetry": "#D95319", "residual": "#7E2F8E"}


def fmt(value, digits=2, percent=False):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "–"
    return f"{100 * value:.0f} %" if percent else f"{value:.{digits}f}"


def run_all(runs, cal):
    detector_objects = {"baseline": detectors.BaselineDetector(), "symmetry": detectors.SymmetryDetector(cal),
                        "residual": detectors.ResidualDetector(cal)}
    outcomes, samples, alarms = defaultdict(list), defaultdict(list), []
    for run in runs:
        truth = evaluate.true_time_to_limit(run.spec, run.true_temps, run.heat_w)
        until = math.inf if run.fell_at_s is None else run.fell_at_s
        for name, detector in detector_objects.items():
            out = detector.run(run.features)
            outcome = evaluate.score_run(run.spec, out, run.fell_at_s)
            outcomes[name].append(outcome)
            for s in evaluate.ttl_samples(out, truth, until_s=until):
                samples[name].append(dict(s, run_id=run.spec.run_id, kind=outcome.kind))
            # every alarm that starts, with the joint and (residual) the channel behind it
            starts = evaluate.alarm_starts(out.t, out.any_alarm)
            starts = starts[starts < until]
            stats = None
            if name == "residual" and starts.size:
                stats = detectors.ResidualDetector._stats(out.signals, out.joint_names)
            onset = math.inf if run.spec.fault is None else run.spec.fault.onset_s
            for t0 in starts:
                k = int(np.flatnonzero(out.t == t0)[0])
                channel = ""
                if stats is not None:
                    # the blamed joint; for "trunk" (overload) the joint with the lowest score
                    names = list(out.joint_names)
                    j = names.index(out.fault_joint[k]) if out.fault_joint[k] in names else int(np.argmin(out.score[k]))
                    channel = max(detectors.RESIDUAL_CHANNELS,
                                  key=lambda c: stats[c][k, j] / cal.thresholds[c])
                alarms.append({"detector": name, "run_id": run.spec.run_id, "scenario": run.spec.scenario,
                               "kind": outcome.kind, "t": float(t0), "after_onset": bool(t0 >= onset),
                               "joint": str(out.fault_joint[k]), "label": str(out.fault_kind[k]),
                               "channel": channel})
    return outcomes, samples, alarms


def criterion(summary) -> dict:
    res, base = summary["residual"], summary["baseline"]
    rate_ok = (res["false_alarms_per_hour"] <= base["false_alarms_per_hour"]
               or res["false_alarms_per_hour"] < CRITERION_FALSE_ALARMS_PER_HOUR)
    return {"residual_detected": res["detected"], "baseline_detected": base["detected"],
            "residual_false_alarms_per_hour": res["false_alarms_per_hour"],
            "baseline_false_alarms_per_hour": base["false_alarms_per_hour"],
            "more_detections": res["detected"] > base["detected"], "false_alarm_rate_ok": rate_ok,
            "limit_per_hour": CRITERION_FALSE_ALARMS_PER_HOUR,
            "residual_beats_baseline": bool(res["detected"] > base["detected"] and rate_ok)}


def overall_table(summary, ttl):
    rows = []
    for name in DETECTORS:
        s, e = summary[name], ttl[name]
        low, high = s["detection_ci"]
        flow, fhigh = s["false_alarms_per_hour_ci"]
        rows.append([name, f"{s['detected']}/{s['faults']} ({fmt(s['detection_rate'], percent=True)}; "
                           f"{fmt(low, percent=True)} to {fmt(high, percent=True)})",
                     f"{s['false_alarms']} in {s['exposure_h']:.1f} h",
                     f"{fmt(s['false_alarms_per_hour'])} ({fmt(flow)} to {fmt(fhigh)})",
                     fmt(s["median_delay_s"], 0), fmt(s["p90_delay_s"], 0),
                     f"{fmt(s['joint_accuracy'], percent=True)} of {s['joint_checked']}",
                     f"{fmt(s['kind_accuracy'], percent=True)} of {s['kind_checked']}" if s["kind_checked"] else "–",
                     fmt(e["median_abs_error_s"] / 60.0, 1) if e["samples"] else "–",
                     fmt(e.get("share_late"), percent=True), fmt(e.get("share_none"), percent=True)])
    return evaluate.markdown_table(
        ["Detector", "Faults detected (95 % CI)", "False alarms", "Per hour (95 % CI)", "Median delay [s]",
         "90th pct delay [s]", "Joint right", "Kind right", "TTL median error [min]", "TTL > 20 % late",
         "TTL not given"], rows)


def group_table(outcomes, key, values, title_key):
    rows = []
    for value in values:
        row = [value]
        for name in DETECTORS:
            group = [o for o in outcomes[name] if key(o) == value]
            s = evaluate.summarize(group)
            if s["faults"]:
                row.append(f"{s['detected']}/{s['faults']}, {fmt(s['median_delay_s'], 0)} s")
            else:
                row.append("–")
        rows.append(row)
    return evaluate.markdown_table([title_key] + [f"{n}: detected, median delay" for n in DETECTORS], rows)


def false_alarm_table(outcomes):
    rows = []
    for scenario in dataset.SCENARIOS:
        row = [scenario]
        for name in DETECTORS:
            s = evaluate.summarize([o for o in outcomes[name] if o.scenario == scenario])
            row.append(f"{s['false_alarms']} in {s['exposure_h']:.1f} h ({fmt(s['false_alarms_per_hour'])}/h)")
        rows.append(row)
    return evaluate.markdown_table(["Scenario"] + list(DETECTORS), rows)


def severity_table(outcomes):
    rows = []
    for kind in faults.KINDS:
        severities = sorted({o.severity for o in outcomes["residual"] if o.kind == kind})
        for sev in severities:
            row = [kind, f"{sev:g} {faults.SEVERITY_UNIT[kind]}"]
            for name in DETECTORS:
                group = [o for o in outcomes[name] if o.kind == kind and o.severity == sev]
                s = evaluate.summarize(group)
                row.append(f"{s['detected']}/{s['faults']}")
            rows.append(row)
    return evaluate.markdown_table(["Kind", "Severity"] + list(DETECTORS), rows)


def plot(outcomes, samples, summary, path, subtitle):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "axes.linewidth": 0.6})
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.0), facecolor=(0.94, 0.94, 0.94))
    for axis in axes.flat:
        axis.set_facecolor("white")
        axis.grid(True, color=(0.15, 0.15, 0.15), alpha=0.15, linewidth=0.5)
        axis.tick_params(direction="in", top=True, right=True)
        axis.set_axisbelow(True)
    rate_ax, delay_ax, fa_ax, ttl_ax = axes.flat

    width = 0.26
    x = np.arange(len(faults.KINDS))
    for i, name in enumerate(DETECTORS):
        rates, low, high = [], [], []
        for kind in faults.KINDS:
            s = evaluate.summarize([o for o in outcomes[name] if o.kind == kind])
            rates.append(s["detection_rate"])
            low.append(s["detection_rate"] - s["detection_ci"][0])
            high.append(s["detection_ci"][1] - s["detection_rate"])
        rate_ax.bar(x + (i - 1) * (width + 0.02), np.array(rates) * 100, width, color=COLORS[name], label=name,
                    yerr=[np.array(low) * 100, np.array(high) * 100],
                    error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": "0.2"})
    rate_ax.set_xticks(x, [k.replace("_", " ") for k in faults.KINDS])
    rate_ax.set_ylim(0, 105)
    rate_ax.set_ylabel("Test faults detected [%]")
    rate_ax.set_title("Detection by fault kind (whiskers: 95 % Wilson interval)")
    rate_ax.legend(loc="upper right", fontsize=7.5, frameon=True, edgecolor="0.6")

    total = len([o for o in outcomes["residual"] if o.kind != "healthy"])
    end_min = 15.0
    for name in DETECTORS:
        delays = np.sort([o.delay_s / 60.0 for o in outcomes[name] if o.detected])
        xs = np.concatenate([[0.0], delays, [end_min]])
        ys = np.concatenate([[0.0], np.arange(1, len(delays) + 1), [len(delays)]]) / total * 100
        delay_ax.step(xs, ys, where="post", color=COLORS[name], linewidth=2.0, label=name)
        delay_ax.text(end_min - 0.1, ys[-1] + 1.2, f"{name} {ys[-1]:.0f} %", ha="right", va="bottom",
                      fontsize=7.5, color="0.15")
    delay_ax.set_xlim(0, end_min)
    delay_ax.set_ylim(0, 105)
    delay_ax.set_xlabel("Time after onset [min]")
    delay_ax.set_ylabel("Test faults detected by then [%]")
    delay_ax.set_title(f"Detection delay, all {total} test faults")
    delay_ax.legend(loc="upper left", fontsize=7.5, frameon=True, edgecolor="0.6")

    for i, name in enumerate(DETECTORS):
        s = summary[name]
        low, high = s["false_alarms_per_hour_ci"]
        fa_ax.errorbar([i], [s["false_alarms_per_hour"]], yerr=[[s["false_alarms_per_hour"] - low],
                                                                 [high - s["false_alarms_per_hour"]]],
                       fmt="o", markersize=8, color=COLORS[name], ecolor="0.2", elinewidth=0.8, capsize=3)
        fa_ax.text(i + 0.08, s["false_alarms_per_hour"], f"{s['false_alarms']} in {s['exposure_h']:.1f} h",
                   fontsize=7.5, va="center", color="0.15")
    fa_ax.axhline(CRITERION_FALSE_ALARMS_PER_HOUR, color="0.25", linestyle="--", linewidth=0.9)
    fa_ax.text(2.45, CRITERION_FALSE_ALARMS_PER_HOUR, "0.5 /h criterion", fontsize=7.5, color="0.25",
               ha="right", va="bottom")
    fa_ax.set_xticks(range(len(DETECTORS)), DETECTORS)
    fa_ax.set_xlim(-0.5, 2.5)
    fa_ax.set_ylim(bottom=0)
    fa_ax.set_ylabel("False alarms per hour")
    fa_ax.set_title("False alarms: healthy runs and fault runs before onset (95 % exact interval)")

    edges = np.arange(0, 31, 5)
    centres = (edges[:-1] + edges[1:]) / 2
    for name in ("baseline", "residual"):
        truth = np.array([s["truth_s"] for s in samples[name]]) / 60.0
        pred = np.array([s["predicted_s"] for s in samples[name]]) / 60.0
        med, q1, q3 = [], [], []
        for a, b in zip(edges[:-1], edges[1:]):
            sel = (truth >= a) & (truth < b)
            p = np.where(np.isfinite(pred[sel]), pred[sel], 120.0)  # "never" drawn at the top
            med.append(np.median(p) if p.size else np.nan)
            q1.append(np.percentile(p, 25) if p.size else np.nan)
            q3.append(np.percentile(p, 75) if p.size else np.nan)
        ttl_ax.fill_between(centres, q1, q3, color=COLORS[name], alpha=0.15, linewidth=0)
        ttl_ax.plot(centres, med, color=COLORS[name], linewidth=2.0, marker="o", markersize=5, label=name)
    ttl_ax.plot([0, 30], [0, 30], color="0.25", linestyle="--", linewidth=0.9, label="predicted = true")
    ttl_ax.set_xlim(0, 30)
    ttl_ax.set_ylim(0, 60)
    ttl_ax.set_xlabel("True time to 70 degC [min]")
    ttl_ax.set_ylabel("Predicted time to 70 degC [min]")
    ttl_ax.set_title("Time to 70 degC, every 10 s (line: median, band: quartiles; no answer drawn at top)")
    ttl_ax.legend(loc="upper left", fontsize=7.5, frameon=True, edgecolor="0.6")

    fig.text(0.995, 0.005, f"Simulation, test split only. {subtitle}", ha="right", va="bottom", fontsize=7,
             color="0.35")
    fig.tight_layout(rect=(0, 0.015, 1, 1))
    fig.savefig(path, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--noise-scale", type=float, default=1.0)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--workers", type=int)
    args = parser.parse_args(argv)
    out_dir = args.out or (REPO / "results" / "gate3" if args.noise_scale == 1.0
                           else REPO / "results" / "gate3" / f"noise_x{args.noise_scale:g}")
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    cal = detectors.Calibration.load(CALIBRATION)
    specs = [s for s in dataset.load_split(SPLIT) if s.split == "test"]
    model = sensors.SensorModel(noise_scale=args.noise_scale)
    runs = pipeline.load_runs(specs, model=model, workers=args.workers)
    print(f"loaded {len(runs)} test runs ({time.perf_counter() - started:.0f} s)", flush=True)
    outcomes, samples, alarms = run_all(runs, cal)
    summary = {name: evaluate.summarize(outcomes[name]) for name in DETECTORS}
    ttl = {name: evaluate.summarize_ttl(samples[name]) for name in DETECTORS}
    verdict = criterion(summary)
    falls = [r for r in runs if r.fell_at_s is not None]

    with open(out_dir / "runs.csv", "w", newline="", encoding="utf-8") as fh:
        rows = [o.to_dict() for name in DETECTORS for o in outcomes[name]]
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with open(out_dir / "ttl.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["detector", "run_id", "kind", "t", "joint", "truth_s",
                                                "predicted_s"])
        writer.writeheader()
        for name in DETECTORS:
            writer.writerows(dict(s, detector=name) for s in samples[name])
    with open(out_dir / "alarms.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(alarms[0]) if alarms else ["detector"])
        writer.writeheader()
        writer.writerows(alarms)
    (out_dir / "summary.json").write_text(json.dumps(
        {"noise_scale": args.noise_scale, "summary": summary, "ttl": ttl, "criterion": verdict,
         "test_runs": len(runs), "falls": [r.spec.run_id for r in falls]}, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    subtitle = (f"Sensor noise x{args.noise_scale:g} of the estimate. Calibration tuned on the tuning split "
                f"(results/m3/calibration.json).")
    plot(outcomes, samples, summary, out_dir / "gate3.png", subtitle)

    residual_false = [a for a in alarms if a["detector"] == "residual" and not a["after_onset"]]
    residual_missed = [o for o in outcomes["residual"] if o.kind != "healthy" and not o.detected]
    lines = [
        "# GATE 3: three detectors on the test split", "",
        f"{len(runs)} test runs (seeds 2000 to 2189), never used for tuning. Sensor noise x{args.noise_scale:g} "
        f"of the estimate. Calibration: `results/m3/calibration.json` from `scripts/m3_tune.py`. "
        f"{len(falls)} runs fell; their alarms after the fall are not counted.", "",
        "## Criterion (fixed in docs/m3_design.md before the test runs were opened)", "",
        f"The residual detector beats the baseline when it detects more test faults at a false alarm rate "
        f"no higher than the baseline's, or below {CRITERION_FALSE_ALARMS_PER_HOUR} per hour.", "",
        f"Result: residual {verdict['residual_detected']} detected at "
        f"{fmt(verdict['residual_false_alarms_per_hour'])}/h, baseline {verdict['baseline_detected']} at "
        f"{fmt(verdict['baseline_false_alarms_per_hour'])}/h: "
        f"**{'the residual beats the baseline' if verdict['residual_beats_baseline'] else 'the residual does NOT beat the baseline'}**.",
        "", "## All test runs", "", overall_table(summary, ttl), "",
        "Delay: from onset to the first alarm that starts after it. Joint right: the joint named at that "
        "alarm, for single-joint faults. Kind right: the fault named, for the residual detector only. "
        "TTL: predicted time to 70 degC every 10 s while the truth is at most 30 min away.", "",
        "## By fault kind", "", group_table(outcomes, lambda o: o.kind, faults.KINDS, "Kind"), "",
        "## By severity", "", severity_table(outcomes), "",
        "## By scenario (faults)", "",
        group_table(outcomes, lambda o: o.scenario if o.kind != "healthy" else None, dataset.SCENARIOS,
                    "Scenario"), "",
        "## False alarms by scenario", "", false_alarm_table(outcomes), "",
        "## Where the residual detector fails", "",
        f"False alarms ({len(residual_false)}):", "",
        evaluate.markdown_table(["Run", "At [s]", "Joint", "Channel", "Label"],
                                [[a["run_id"], f"{a['t']:.0f}", a["joint"], a["channel"], a["label"]]
                                 for a in residual_false]) if residual_false else "None.", "",
        f"Missed faults ({len(residual_missed)}):", "",
        evaluate.markdown_table(["Run", "Kind", "Joint", "Severity", "Fell first"],
                                [[o.run_id, o.kind, o.joint, f"{o.severity:g}", "yes" if o.fell_first else ""]
                                 for o in residual_missed]) if residual_missed else "None.", "",
        "![GATE 3](gate3.png)", "",
        "Made by `scripts/gate3_evaluate.py`. Every number above comes from `summary.json`, `runs.csv`, "
        "`alarms.csv` and `ttl.csv` in this folder.", "",
    ]
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines[:40]))
    print(f"done in {time.perf_counter() - started:.0f} s -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
