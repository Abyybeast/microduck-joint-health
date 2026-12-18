"""GATE 0: reproduce the standing and squat probe of PLAN.md section 3.

Runs the six probe cases with the probe settings (scene_backlash.xml, home
pose, 7.4 V, voltage drop gain 0.1, 5 ms step, virtual gantry, mean from
t = 2 s to 22 s) and compares the knee heat with the numbers in the plan.

Also records what the comparison alone hides: how the healthy squat changes
over time, what the gantry had to do, and a time-step halving check.

Usage:  python scripts/gate0_reproduce.py
Writes: results/gate0/comparison.csv, comparison.md, summary.json
        runs/gate0/*.npz (raw runs, not in Git)
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

from joint_health import evaluate
from joint_health import sim_runner as sr

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "results" / "gate0"
RUNS = REPO / "runs" / "gate0"

WINDOW = (2.0, 22.0)  # s, the probe's averaging window
TOLERANCE = 0.15  # GATE 0 criterion
GRAVITY = 9.81  # m/s^2
KNEES = ("left_knee", "right_knee")

# PLAN.md section 3: probe knee heat (left [W], right [W]) and its left/right ratio.
REFERENCE = {
    "Standing": (0.029, 0.026, 1.09),
    "Squat, healthy": (0.782, 0.762, 1.03),
    "Squat, left knee friction x2": (0.693, 0.771, 0.90),
    "Squat, left knee friction x3": (0.599, 0.724, 0.83),
    "Squat, left knee friction x5": (0.181, 0.341, 0.53),
    "Squat, +200 g on trunk": (1.378, 1.332, 1.03),
}

CASES = {
    "Standing": sr.Scenario(name="standing"),
    "Squat, healthy": sr.Scenario(name="squat_healthy", squat=True),
    "Squat, left knee friction x2": sr.Scenario(
        name="squat_left_knee_friction_x2", squat=True, friction_scale={"left_knee": 2.0}),
    "Squat, left knee friction x3": sr.Scenario(
        name="squat_left_knee_friction_x3", squat=True, friction_scale={"left_knee": 3.0}),
    "Squat, left knee friction x5": sr.Scenario(
        name="squat_left_knee_friction_x5", squat=True, friction_scale={"left_knee": 5.0}),
    "Squat, +200 g on trunk": sr.Scenario(
        name="squat_plus_200g", squat=True, trunk_extra_mass_kg=0.2),
}

DRIFT_WINDOWS = ((2.0, 5.0), (5.0, 10.0), (10.0, 15.0), (15.0, 22.0), (22.0, 30.0), (30.0, 60.0))


def percent(fraction: float) -> str:
    return f"{100.0 * fraction:+.1f}%"


def knee_columns(result: sr.RunResult):
    return [result.joint_names.index(name) for name in KNEES]


def compare(label: str, result: sr.RunResult) -> dict:
    heat = sr.mean_heat(result, *WINDOW)
    left, right = (heat[name] for name in KNEES)
    ref_left, ref_right, ref_ratio = REFERENCE[label]
    inside = (result.t >= WINDOW[0]) & (result.t < WINDOW[1])
    columns = knee_columns(result)
    return {
        "case": label,
        "reference_left_w": ref_left,
        "left_copper_w": left["copper_w"],
        "left_difference": evaluate.relative_difference(left["copper_w"], ref_left),
        "reference_right_w": ref_right,
        "right_copper_w": right["copper_w"],
        "right_difference": evaluate.relative_difference(right["copper_w"], ref_right),
        "reference_ratio": ref_ratio,
        "ratio": left["copper_w"] / right["copper_w"],
        "left_friction_w": left["friction_w"],
        "right_friction_w": right["friction_w"],
        "within_tolerance": bool(
            evaluate.within_tolerance(left["copper_w"], ref_left, TOLERANCE)
            and evaluate.within_tolerance(right["copper_w"], ref_right, TOLERANCE)
        ),
        # what the run looked like behind the mean
        "ground_force_over_weight": float(
            result.ground_force_z[inside].mean() / (result.total_mass_kg * GRAVITY)),
        "gantry_force_max_n": float(np.linalg.norm(result.gantry_force[inside], axis=1).max()),
        "gantry_torque_max_nm": float(np.linalg.norm(result.gantry_torque[inside], axis=1).max()),
        "tilt_max_deg": float(np.degrees(np.arccos(result.trunk_up[inside, 2].min()))),
        "trunk_height_min_m": float(result.trunk_pos[inside, 2].min()),
        "left_knee_travel_rad": float(np.ptp(result.q[inside][:, columns[0]])),
        "right_knee_travel_rad": float(np.ptp(result.q[inside][:, columns[1]])),
        "heat_by_joint": heat,
    }


def drift(result: sr.RunResult) -> list[dict]:
    """Knee heat and motion of one run, window by window."""
    left, right = knee_columns(result)
    rows = []
    for start, end in DRIFT_WINDOWS:
        inside = (result.t >= start) & (result.t < end)
        if not inside.any():
            continue
        rows.append({
            "window_s": [start, end],
            "left_copper_w": float(result.copper_w[inside, left].mean()),
            "right_copper_w": float(result.copper_w[inside, right].mean()),
            "trunk_height_m": float(result.trunk_pos[inside, 2].mean()),
            "left_knee_travel_rad": float(np.ptp(result.q[inside, left])),
            "left_knee_error_rad": float(
                (result.q_target[inside, left] - result.q[inside, left]).mean()),
            "gantry_torque_mean_nm": float(
                np.linalg.norm(result.gantry_torque[inside], axis=1).mean()),
            "tilt_max_deg": float(np.degrees(np.arccos(result.trunk_up[inside, 2].min()))),
        })
    return rows


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    started = time.time()

    rows, meta = [], None
    for label, scenario in CASES.items():
        result = sr.run(scenario)
        result.save(RUNS / f"{scenario.name}.npz")
        rows.append(compare(label, result))
        meta = result.meta
        print(f"ran {label}")

    long_squat = sr.run(sr.Scenario(name="squat_healthy_60s", squat=True, duration_s=60.0))
    long_squat.save(RUNS / "squat_healthy_60s.npz")
    drift_rows = drift(long_squat)

    half_step = sr.run(sr.Scenario(name="squat_healthy_half_step", squat=True, timestep=0.0025))
    half_heat = sr.mean_heat(half_step, *WINDOW)
    healthy = rows[1]
    step_check = {
        name: {
            "step_5ms_w": healthy[f"{side}_copper_w"],
            "step_2p5ms_w": half_heat[name]["copper_w"],
            "difference": evaluate.relative_difference(
                half_heat[name]["copper_w"], healthy[f"{side}_copper_w"]),
        }
        for side, name in zip(("left", "right"), KNEES)
    }

    gate_pass = bool(healthy["within_tolerance"])
    summary = {
        "gate": "GATE 0",
        "criterion": "healthy squat knee heat within 15% of PLAN.md section 3",
        "pass": gate_pass,
        "heat_definition": "copper loss only: (motor torque / kt)^2 * R, mean over the window",
        "window_s": list(WINDOW),
        "tolerance": TOLERANCE,
        "versions": meta,
        "cases": rows,
        "healthy_squat_over_time": drift_rows,
        "time_step_halving": step_check,
        "wall_time_s": round(time.time() - started, 1),
    }
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    fields = [key for key in rows[0] if key != "heat_by_joint"]
    with (RESULTS / "comparison.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    comparison = evaluate.markdown_table(
        ["Case", "Left knee: plan [W]", "here [W]", "diff", "Right knee: plan [W]", "here [W]",
         "diff", "L/R ratio: plan", "here", "Within 15%"],
        [[r["case"],
          f"{r['reference_left_w']:.3f}", f"{r['left_copper_w']:.3f}", percent(r["left_difference"]),
          f"{r['reference_right_w']:.3f}", f"{r['right_copper_w']:.3f}",
          percent(r["right_difference"]),
          f"{r['reference_ratio']:.2f}", f"{r['ratio']:.2f}",
          "yes" if r["within_tolerance"] else "no"] for r in rows],
    )
    behind = evaluate.markdown_table(
        ["Case", "Ground force / weight", "Gantry force max [N]", "Gantry torque max [N m]",
         "Tilt max [deg]", "Trunk height min [m]", "Left knee travel [rad]",
         "Right knee travel [rad]", "Knee friction heat L / R [W]"],
        [[r["case"], f"{r['ground_force_over_weight']:.3f}", f"{r['gantry_force_max_n']:.2f}",
          f"{r['gantry_torque_max_nm']:.2f}", f"{r['tilt_max_deg']:.1f}",
          f"{r['trunk_height_min_m']:.3f}", f"{r['left_knee_travel_rad']:.3f}",
          f"{r['right_knee_travel_rad']:.3f}",
          f"{r['left_friction_w']:.4f} / {r['right_friction_w']:.4f}"] for r in rows],
    )
    over_time = evaluate.markdown_table(
        ["Window [s]", "Left knee [W]", "Right knee [W]", "Trunk height [m]",
         "Left knee travel [rad]", "Left knee target minus angle [rad]",
         "Gantry torque mean [N m]", "Tilt max [deg]"],
        [[f"{d['window_s'][0]:g} to {d['window_s'][1]:g}", f"{d['left_copper_w']:.3f}",
          f"{d['right_copper_w']:.3f}", f"{d['trunk_height_m']:.3f}",
          f"{d['left_knee_travel_rad']:.3f}", f"{d['left_knee_error_rad']:+.3f}",
          f"{d['gantry_torque_mean_nm']:.2f}", f"{d['tilt_max_deg']:.1f}"] for d in drift_rows],
    )
    halving = evaluate.markdown_table(
        ["Knee", "5 ms step [W]", "2.5 ms step [W]", "diff"],
        [[name, f"{c['step_5ms_w']:.3f}", f"{c['step_2p5ms_w']:.3f}", percent(c["difference"])]
         for name, c in step_check.items()],
    )
    report = "\n\n".join([
        "# GATE 0: reproduction of the standing and squat probe",
        "Generated by `scripts/gate0_reproduce.py`. Simulation only. "
        f"MuJoCo {meta['mujoco']}, BAM {meta['bam']} ({meta['bam_model']}), "
        f"microduck_rl @ {meta['microduck_rl_commit'][:7]}.",
        f"Result: **{'PASS' if gate_pass else 'FAIL'}** "
        "(criterion: healthy squat knee heat within 15% of PLAN.md section 3).",
        "## Knee heat against the plan",
        "Heat here is copper loss only, `(motor torque / kt)^2 * R`, "
        f"averaged from t = {WINDOW[0]:g} s to {WINDOW[1]:g} s.",
        comparison,
        "## Behind the averages",
        "The gantry applies no vertical force. Ground force over weight shows that the legs "
        "carry the whole robot. The gantry force, torque and tilt show how much the gantry "
        "had to hold the trunk.",
        behind,
        "## The healthy squat over time",
        "One 60 s run of the healthy squat, same settings. The commanded knee travel is 0.4 rad.",
        over_time,
        "## Time-step halving, healthy squat",
        halving,
    ])
    (RESULTS / "comparison.md").write_text(report + "\n", encoding="utf-8")
    print(report)
    return 0 if gate_pass else 1


if __name__ == "__main__":
    sys.exit(main())
