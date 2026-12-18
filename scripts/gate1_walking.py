"""GATE 1: walking data from the upstream velstand policy (PLAN.md, M1).

Records standing, straight walking, turning left and right with velstand.onnx
of the pinned policy set (v11), and the open-loop squat on the gantry, for
several seeds. Every run uses scene_backlash.xml, 7.4 V, voltage drop gain
0.1, a 5 ms step and upstream's BAM command delay (3 to 6 physics steps); the
seed draws that delay, the only random part of a run.

GATE 1 criteria, fixed before the batch was run (after one single-seed smoke
test that gave about 0.16 m/s and 3.1 times the standing leg heat):

1. The duck truly travels forward: on every walking seed it never tilts past
   60 deg, the feet carry at least 95% of the vertical floor force, the mean
   speed along its heading is at least 0.05 m/s and the straight-line distance
   covered is at least 1 m over the window.
2. Walking loads the legs clearly more than standing: the copper heat of the
   ten leg servos while walking, on the lowest walking seed, is at least twice
   that of standing on the highest standing seed.

Usage:  python scripts/gate1_walking.py   (fetches the policy first if needed)
Writes: results/gate1/report.md, runs.csv, summary.json, gate1.png
        runs/gate1/*.npz (raw runs, not in Git)
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

from joint_health import evaluate, gait, policies
from joint_health import sim_runner as sr

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "results" / "gate1"
RUNS = REPO / "runs" / "gate1"

DURATION_S = 30.0
WINDOW = (5.0, 30.0)  # s; the first seconds are the start from the home pose
SEEDS = range(5)
GRAVITY = 9.81  # m/s^2
KNEES = ("left_knee", "right_knee")

# Commands (vx [m/s], vy [m/s], wz [rad/s]). 0.3 m/s is infer_policy.py's forward key and
# inside the pad's 0.4 m/s; 1.0 rad/s is the pad's turn limit ([pad_drive] in robotd.toml).
POLICY_COMMANDS = {
    "stand": (0.0, 0.0, 0.0),
    "walk": (0.3, 0.0, 0.0),
    "turn_left": (0.0, 0.0, 1.0),
    "turn_right": (0.0, 0.0, -1.0),
}
LABELS = {
    "stand": "Standing", "walk": "Walking 0.3 m/s", "turn_left": "Turning left 1.0 rad/s",
    "turn_right": "Turning right 1.0 rad/s", "squat": "Open-loop squat (gantry)",
}

MIN_FORWARD_SPEED = 0.05  # m/s
MIN_NET_TRAVEL = 1.0  # m over the window
MAX_OFF_FOOT_SHARE = 0.05
MIN_LOAD_RATIO = 2.0  # leg heat walking / standing

LEG_PAIRS = ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")
SQUAT_PERIOD_S = 1.0 / sr.SQUAT_FREQUENCY_HZ
STALL_THRESHOLD_RAD = 0.1 * 4.0 * sr.SQUAT_AMPLITUDE  # as in GATE 0: 10% of the commanded travel


def scenario(kind: str, seed: int, policy: Path) -> sr.Scenario:
    name = f"{kind}_seed{seed}"
    if kind == "squat":
        return sr.Scenario(name=name, duration_s=DURATION_S, squat=True,
                           command_delay=True, seed=seed)
    if kind == "squat_no_delay":  # deterministic: one run, no seed
        return sr.Scenario(name=kind, duration_s=DURATION_S, squat=True)
    return sr.Scenario(name=name, duration_s=DURATION_S, policy=str(policy),
                       command=POLICY_COMMANDS[kind], command_delay=True, seed=seed)


def measure(kind: str, seed: int, result: sr.RunResult) -> dict:
    t, inside = result.t, (result.t >= WINDOW[0]) & (result.t < WINDOW[1])
    heat = sr.mean_heat(result, *WINDOW)
    legs = [result.joint_names[i] for i in gait.leg_joints(result.joint_names)]
    left, right = (heat[name]["copper_w"] for name in KNEES)
    open_loop = result.scenario.policy is None
    knees = [result.joint_names.index(name) for name in KNEES]
    travel = [sr.travel_per_cycle(t, result.q[:, k], SQUAT_PERIOD_S, 0.0, DURATION_S)
              for k in knees] if open_loop else None
    return {
        "scenario": kind,
        "seed": seed,
        "forward_speed_mps": None if open_loop else gait.forward_speed(
            t, result.trunk_pos, result.trunk_quat, *WINDOW),
        "net_travel_m": None if open_loop else gait.net_travel(t, result.trunk_pos, *WINDOW),
        "yaw_rate_radps": None if open_loop else gait.yaw_rate(t, result.trunk_quat, *WINDOW),
        "fell": gait.fell(result.trunk_up),
        "tilt_max_deg": float(gait.tilt_deg(result.trunk_up).max()),
        "trunk_height_mean_m": float(result.trunk_pos[inside, 2].mean()),
        "ground_force_over_weight": float(
            result.ground_force_z[inside].mean() / (result.total_mass_kg * GRAVITY)),
        "off_foot_share": sr.off_foot_share(result, *WINDOW),
        "leg_copper_w": float(sum(heat[name]["copper_w"] for name in legs)),
        "leg_friction_w": float(sum(heat[name]["friction_w"] for name in legs)),
        "left_knee_copper_w": left,
        "right_knee_copper_w": right,
        "knee_ratio": left / right,
        # squat only: how well the knees follow the 0.4 rad per cycle command
        "left_knee_cycle_travel_rad": None if travel is None else float(
            travel[0][1][travel[0][0] >= WINDOW[0]].mean()),
        "right_knee_cycle_travel_rad": None if travel is None else float(
            travel[1][1][travel[1][0] >= WINDOW[0]].mean()),
        "left_knee_stall_s": None if travel is None else sr.stall_time(*travel[0], STALL_THRESHOLD_RAD),
        "right_knee_stall_s": None if travel is None else sr.stall_time(*travel[1], STALL_THRESHOLD_RAD),
        "heat_by_joint": heat,
    }


def mirror(rows_of_runs: list[sr.RunResult]) -> list[dict]:
    """Left leg against the mirrored right leg, mean over the window and the runs.

    The two legs are mirror images: upstream's home pose negates every right
    joint, so ``-right`` is directly comparable with ``left``.
    """
    rows = []
    for pair in LEG_PAIRS:
        values = {key: [] for key in ("q_l", "q_r", "target_l", "target_r", "torque_l", "torque_r")}
        for result in rows_of_runs:
            inside = (result.t >= WINDOW[0]) & (result.t < WINDOW[1])
            left = result.joint_names.index(f"left_{pair}")
            right = result.joint_names.index(f"right_{pair}")
            for key, array in (("q", result.q), ("target", result.q_target), ("torque", result.torque)):
                values[f"{key}_l"].append(array[inside, left].mean())
                values[f"{key}_r"].append(-array[inside, right].mean())
        rows.append({"joint": pair, **{k: float(np.mean(v)) for k, v in values.items()}})
    return rows


def spread(rows: list[dict], key: str) -> dict:
    values = np.array([r[key] for r in rows], dtype=float)
    return {"mean": float(values.mean()), "min": float(values.min()), "max": float(values.max())}


def cell(stats: dict, digits: int) -> str:
    return f"{stats['mean']:.{digits}f} ({stats['min']:.{digits}f} to {stats['max']:.{digits}f})"


def share(fraction: float) -> str:
    return f"{round(100.0 * fraction, 1) + 0.0:.1f}%"


def gate(rows_by_kind: dict) -> dict:
    walks, stands = rows_by_kind["walk"], rows_by_kind["stand"]
    travel_checks = [{
        "seed": r["seed"],
        "upright": not r["fell"],
        "on_feet": r["off_foot_share"] <= MAX_OFF_FOOT_SHARE,
        "forward_speed": r["forward_speed_mps"] >= MIN_FORWARD_SPEED,
        "net_travel": r["net_travel_m"] >= MIN_NET_TRAVEL,
    } for r in walks]
    travels = all(all(v for k, v in c.items() if k != "seed") for c in travel_checks)
    lowest_walk = min(r["leg_copper_w"] for r in walks)
    highest_stand = max(r["leg_copper_w"] for r in stands)
    load_ratio = lowest_walk / highest_stand
    loads = load_ratio >= MIN_LOAD_RATIO
    return {
        "travels_forward": travels,
        "travel_checks": travel_checks,
        "loads_legs_more": loads,
        "lowest_walking_leg_copper_w": lowest_walk,
        "highest_standing_leg_copper_w": highest_stand,
        "load_ratio": load_ratio,
        "pass": bool(travels and loads),
    }


def plot(rows_by_kind: dict, results: dict, joint_names, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # MATLAB figure look: grey window, white boxed axes, grid, default ColorOrder,
    # one colour per scenario in both panels.
    matlab = ["#0072BD", "#D95319", "#EDB120", "#7E2F8E", "#77AC30"]
    color = dict(zip(("stand", "walk", "turn_left", "turn_right", "squat"), matlab))
    plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "axes.linewidth": 0.6})
    fig, (paths, bars) = plt.subplots(
        1, 2, figsize=(13, 4.8), gridspec_kw={"width_ratios": [1, 2.3]}, facecolor=(0.94, 0.94, 0.94))
    for axis in (paths, bars):
        axis.set_facecolor("white")
        axis.grid(True, color=(0.15, 0.15, 0.15), alpha=0.15, linewidth=0.5)
        for spine in axis.spines.values():
            spine.set_visible(True)
        axis.tick_params(direction="in", top=True, right=True)

    for kind in ("stand", "walk", "turn_left", "turn_right"):
        for j, seed in enumerate(SEEDS):
            pos = results[(kind, seed)].trunk_pos
            paths.plot(pos[:, 0], pos[:, 1], color=color[kind], linewidth=0.9,
                       label=LABELS[kind] if j == 0 else None)
    paths.plot(0.0, 0.0, "ko", markersize=4, label="Start")
    paths.set_aspect("equal", adjustable="datalim")
    paths.set_xlabel("x [m]")
    paths.set_ylabel("y [m]")
    paths.set_title(f"Trunk path, {len(SEEDS)} seeds, 0 to {DURATION_S:g} s")
    paths.legend(loc="upper left", fontsize=8, frameon=True, edgecolor="0.6")

    legs = gait.leg_joints(joint_names)
    kinds = ("stand", "walk", "turn_left", "turn_right", "squat")
    width = 0.8 / len(kinds)
    x = np.arange(len(legs))
    for i, kind in enumerate(kinds):
        heat = np.array([[r["heat_by_joint"][joint_names[j]]["copper_w"] for j in legs]
                         for r in rows_by_kind[kind]])
        mean = heat.mean(axis=0)
        bars.bar(x + (i - 2) * width, mean, width, color=color[kind], label=LABELS[kind],
                 yerr=[mean - heat.min(axis=0), heat.max(axis=0) - mean],
                 error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": "0.2"})
    bars.set_xticks(x, [joint_names[j].replace("_", " ") for j in legs], rotation=30, ha="right")
    bars.set_ylabel("Copper heat [W]")
    bars.set_title(f"Leg servo copper heat, mean from {WINDOW[0]:g} s to {WINDOW[1]:g} s "
                   f"(bars: mean, whiskers: min to max over seeds)")
    bars.legend(loc="upper left", fontsize=8, frameon=True, edgecolor="0.6")
    fig.text(0.995, 0.01, "Simulation. Heat = copper loss (motor torque / kt)^2 * R with BAM "
             "constants; no thermal model yet.", ha="right", va="bottom", fontsize=7, color="0.35")
    fig.tight_layout()
    fig.savefig(path, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    policy = policies.fetch("velstand.onnx")

    results, rows_by_kind, meta = {}, {}, {}
    for kind in (*POLICY_COMMANDS, "squat"):
        rows_by_kind[kind] = []
        for seed in SEEDS:
            result = sr.run(scenario(kind, seed, policy))
            result.save(RUNS / f"{result.scenario.name}.npz")
            results[(kind, seed)] = result
            rows_by_kind[kind].append(measure(kind, seed, result))
            meta.setdefault("policy_run" if result.scenario.policy else "squat_run", result.meta)
        print(f"ran {kind}")
    no_delay = sr.run(scenario("squat_no_delay", 0, policy))
    no_delay.save(RUNS / f"{no_delay.scenario.name}.npz")
    no_delay_row = {k: v for k, v in measure("squat_no_delay", 0, no_delay).items()
                    if k != "heat_by_joint"}
    print("ran squat without the command delay")

    verdict = gate(rows_by_kind)
    aggregates = {
        kind: {key: spread(rows, key) for key in (
            "leg_copper_w", "leg_friction_w", "left_knee_copper_w", "right_knee_copper_w",
            "knee_ratio", "tilt_max_deg", "trunk_height_mean_m", "ground_force_over_weight",
            "off_foot_share") + (
                ("left_knee_cycle_travel_rad", "right_knee_cycle_travel_rad") if kind == "squat"
                else ("forward_speed_mps", "net_travel_m", "yaw_rate_radps"))}
        for kind, rows in rows_by_kind.items()
    }
    stands = [results[("stand", seed)] for seed in SEEDS]
    standing_feet = [
        result.foot_force_z[(result.t >= WINDOW[0]) & (result.t < WINDOW[1])].mean(axis=0)
        for result in stands]
    standing_symmetry = {
        "left_foot_force_n": float(np.mean([f[0] for f in standing_feet])),
        "right_foot_force_n": float(np.mean([f[1] for f in standing_feet])),
        "left_vs_mirrored_right": mirror(stands),
    }
    joint_names = results[("walk", 0)].joint_names
    heat_by_joint = {
        kind: {name: spread([{"v": r["heat_by_joint"][name]["copper_w"]} for r in rows], "v")
               for name in joint_names}
        for kind, rows in rows_by_kind.items()
    }
    summary = {
        "gate": "GATE 1",
        "criteria": {
            "travels_forward": (
                f"every walking seed: never tilts past {gait.FALL_TILT_DEG:g} deg, at most "
                f"{MAX_OFF_FOOT_SHARE:.0%} of the vertical floor force off the feet, speed along "
                f"the heading >= {MIN_FORWARD_SPEED} m/s, straight-line travel >= "
                f"{MIN_NET_TRAVEL} m over the window"),
            "loads_legs_more": (
                f"leg copper heat of the lowest walking seed >= {MIN_LOAD_RATIO:g} x that of the "
                "highest standing seed"),
        },
        "pass": verdict["pass"],
        "verdict": verdict,
        "heat_definition": "copper loss only: (motor torque / kt)^2 * R, mean over the window",
        "duration_s": DURATION_S,
        "window_s": list(WINDOW),
        "seeds": list(SEEDS),
        "commands": {k: list(v) for k, v in POLICY_COMMANDS.items()},
        "versions": meta,
        "aggregates": aggregates,
        "copper_w_by_joint": heat_by_joint,
        "standing_symmetry": standing_symmetry,
        "squat_without_command_delay": no_delay_row,
        "stall_threshold_rad": STALL_THRESHOLD_RAD,
        "runs": [{k: v for k, v in r.items() if k != "heat_by_joint"}
                 for rows in rows_by_kind.values() for r in rows],
    }
    (RESULTS / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")

    flat = summary["runs"]
    with (RESULTS / "runs.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(flat[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(flat)

    plot(rows_by_kind, results, joint_names, RESULTS / "gate1.png")

    def motion(kind: str, key: str, digits: int) -> str:
        return "–" if key not in aggregates[kind] else cell(aggregates[kind][key], digits)

    overview = evaluate.markdown_table(
        ["Scenario", "Speed along heading [m/s]", "Straight-line travel [m]", "Turn rate [rad/s]",
         "Leg copper heat [W]", "Leg friction heat [W]", "Falls", "Tilt max [deg]",
         "Weight off the feet, max"],
        [[LABELS[kind], motion(kind, "forward_speed_mps", 3), motion(kind, "net_travel_m", 2),
          motion(kind, "yaw_rate_radps", 2), cell(aggregates[kind]["leg_copper_w"], 2),
          cell(aggregates[kind]["leg_friction_w"], 2),
          f"{sum(r['fell'] for r in rows_by_kind[kind])} of {len(SEEDS)}",
          f"{aggregates[kind]['tilt_max_deg']['max']:.1f}",
          share(aggregates[kind]["off_foot_share"]["max"])] for kind in rows_by_kind],
    )
    knees = evaluate.markdown_table(
        ["Scenario", "Left knee [W]", "Right knee [W]", "L/R ratio", "Trunk height [m]",
         "Floor force / weight"],
        [[LABELS[kind], cell(aggregates[kind]["left_knee_copper_w"], 3),
          cell(aggregates[kind]["right_knee_copper_w"], 3), cell(aggregates[kind]["knee_ratio"], 2),
          cell(aggregates[kind]["trunk_height_mean_m"], 3),
          cell(aggregates[kind]["ground_force_over_weight"], 3)] for kind in rows_by_kind],
    )
    by_joint = evaluate.markdown_table(
        ["Joint"] + [LABELS[kind] for kind in rows_by_kind],
        [[name] + [f"{heat_by_joint[kind][name]['mean']:.3f}" for kind in rows_by_kind]
         for name in joint_names],
    )
    checks = evaluate.markdown_table(
        ["Walking seed", "Upright", "On its feet", "Speed >= 0.05 m/s", "Travel >= 1 m"],
        [[c["seed"]] + ["yes" if c[k] else "no" for k in
                        ("upright", "on_feet", "forward_speed", "net_travel")]
         for c in verdict["travel_checks"]],
    )
    symmetry = evaluate.markdown_table(
        ["Joint", "Angle L [rad]", "Angle R, mirrored [rad]", "Target L [rad]",
         "Target R, mirrored [rad]", "Motor torque L [N m]", "Motor torque R, mirrored [N m]"],
        [[r["joint"], f"{r['q_l']:+.3f}", f"{r['q_r']:+.3f}", f"{r['target_l']:+.3f}",
          f"{r['target_r']:+.3f}", f"{r['torque_l']:+.3f}", f"{r['torque_r']:+.3f}"]
         for r in standing_symmetry["left_vs_mirrored_right"]],
    )

    def stalls(rows: list[dict], key: str) -> str:
        values = sorted({"never" if r[key] is None else f"{r[key]:g}" for r in rows})
        return " or ".join(values)

    squats = rows_by_kind["squat"]
    squat_table = evaluate.markdown_table(
        ["Squat", "Left knee [W]", "Right knee [W]", "L/R ratio",
         "Knee travel per cycle L / R [rad]", "Knee stalls at L / R [s]", "Trunk height [m]"],
        [[f"With the command delay, {len(SEEDS)} seeds",
          cell(aggregates["squat"]["left_knee_copper_w"], 3),
          cell(aggregates["squat"]["right_knee_copper_w"], 3),
          cell(aggregates["squat"]["knee_ratio"], 2),
          f"{aggregates['squat']['left_knee_cycle_travel_rad']['mean']:.3f} / "
          f"{aggregates['squat']['right_knee_cycle_travel_rad']['mean']:.3f}",
          f"{stalls(squats, 'left_knee_stall_s')} / {stalls(squats, 'right_knee_stall_s')}",
          cell(aggregates["squat"]["trunk_height_mean_m"], 3)],
         ["Without the delay, 1 run (this 30 s run and 5-30 s window, not GATE 0's 22 s and 2-22 s)",
          f"{no_delay_row['left_knee_copper_w']:.3f}", f"{no_delay_row['right_knee_copper_w']:.3f}",
          f"{no_delay_row['knee_ratio']:.2f}",
          f"{no_delay_row['left_knee_cycle_travel_rad']:.3f} / "
          f"{no_delay_row['right_knee_cycle_travel_rad']:.3f}",
          f"{stalls([no_delay_row], 'left_knee_stall_s')} / "
          f"{stalls([no_delay_row], 'right_knee_stall_s')}",
          f"{no_delay_row['trunk_height_mean_m']:.3f}"]],
    )
    pm = meta["policy_run"]
    report = "\n\n".join([
        "# GATE 1: walking data",
        "Generated by `scripts/gate1_walking.py`. Simulation only. "
        f"MuJoCo {pm['mujoco']}, BAM {pm['bam']} ({pm['bam_model']}; "
        + "; ".join(f"`{motor_name}` on `{pattern}`" for pattern, motor_name in pm["servo_overrides"])
        + f", plastic-gear `xl330` elsewhere), microduck_rl @ {pm['microduck_rl_commit'][:7]}, scene "
        f"`{pm['scene']}`, policy `{pm['policy']['file']}` of `{policies.POLICY_REPO}` "
        f"{policies.POLICY_VERSION} (sha256 `{pm['policy']['sha256'][:12]}`, "
        f"{pm['policy']['obs_len']} observations, {pm['policy']['action_len']} actions).",
        f"Result: **{'GO' if verdict['pass'] else 'NO-GO'}**. Travels forward: "
        f"{'yes' if verdict['travels_forward'] else 'no'}. Loads the legs at least "
        f"{MIN_LOAD_RATIO:g} times more than standing: {'yes' if verdict['loads_legs_more'] else 'no'} "
        f"(lowest walking seed {verdict['lowest_walking_leg_copper_w']:.2f} W against highest "
        f"standing seed {verdict['highest_standing_leg_copper_w']:.2f} W, "
        f"{verdict['load_ratio']:.2f} times).",
        "## Setup",
        f"{len(SEEDS)} seeds per scenario, {DURATION_S:g} s each, measures over "
        f"t = {WINDOW[0]:g} s to {WINDOW[1]:g} s. Every run has upstream's BAM command delay "
        "(3 to 6 physics steps of 5 ms, as in training); the seed draws it. The four policy "
        "scenarios have no gantry: the policy balances the duck. The squat is the open-loop "
        "squat of GATE 0 on the gantry, now with the command delay, because velstand does not "
        "crouch (upstream: body z is not learned).",
        "Heat is copper loss only, `(motor torque / kt)^2 * R`; friction heat is the work of "
        "the joint friction. Speed along the heading counts the whole curved path; "
        "straight-line travel is the distance from the first to the last point of the window. "
        "Cells show the mean over seeds and, in brackets, the lowest and highest seed.",
        overview,
        "## Walking, seed by seed",
        checks,
        "## Knees",
        knees,
        "## Standing: left leg against the mirrored right leg",
        "Upstream's home pose negates every right-leg joint, so the right-leg values are "
        "negated here and compare directly with the left. Means over the window and the "
        f"{len(SEEDS)} standing seeds. Vertical foot force: left "
        f"{standing_symmetry['left_foot_force_n']:.2f} N, right "
        f"{standing_symmetry['right_foot_force_n']:.2f} N.",
        symmetry,
        "## Squat: knee travel and the command delay",
        f"The squat commands {4.0 * sr.SQUAT_AMPLITUDE:g} rad of knee travel per "
        f"{SQUAT_PERIOD_S:g} s cycle. Travel is the mean per cycle over the window; a knee "
        f"counts as stalled from the first cycle after which its travel stays below "
        f"{STALL_THRESHOLD_RAD:g} rad, over the whole run.",
        squat_table,
        "## Copper heat by joint, mean over seeds [W]",
        by_joint,
        "![Trunk paths and leg heat](gate1.png)",
    ])
    (RESULTS / "report.md").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report)
    print(f"\nwall time {time.time() - started:.1f} s")
    return 0 if verdict["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
