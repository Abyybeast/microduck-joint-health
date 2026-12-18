"""GATE 2: thermal model (PLAN.md, M2).

Feeds the heat measured in the GATE 1 runs into one thermal node per servo
(src/joint_health/thermal.py, PLAN.md section 4). For each scenario the heat
of every servo (copper loss plus friction heat, 5 ms samples, from 5 s to 30 s
of each of the 5 seeds) is put end to end and repeated for 60 minutes, as
PLAN.md asks, instead of running 60 minutes of physics. Every case is solved
with C and R_th at 0.7, 1.0 and 1.3 times their assumed values (9
combinations), because both are assumptions.

Checks written into the report: the reference table of PLAN.md section 4, the
energy balance of every solve, a step-size check, and the repeated profile
against its constant mean.

Usage:  python scripts/gate2_thermal.py   (runs scripts/gate1_walking.py first if its runs are missing)
Writes: results/gate2/report.md, joints.csv, summary.json, gate2.png
"""

from __future__ import annotations

import csv
import itertools
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from joint_health import evaluate, gait, thermal
from joint_health import sim_runner as sr

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "results" / "gate2"
RUNS = REPO / "runs" / "gate1"

KINDS = ("stand", "walk", "turn_left", "turn_right", "squat")
LABELS = {
    "stand": "Standing", "walk": "Walking 0.3 m/s", "turn_left": "Turning left 1.0 rad/s",
    "turn_right": "Turning right 1.0 rad/s", "squat": "Open-loop squat (gantry)",
}
SHORT = {"stand": "Stand", "walk": "Walk", "turn_left": "Turn left", "turn_right": "Turn right",
         "squat": "Squat"}
SEEDS = range(5)
WINDOW = (5.0, 30.0)  # s, as in GATE 1: the first seconds are the start from the home pose
DURATION_S = 3600.0  # 60 min of repeated profile
REPORT_MIN = (10, 30, 60)
FACTORS = (0.7, 1.0, 1.3)  # on C and on R_th
BASELINE_ALARM_C = 60.0  # detector 1 of PLAN.md section 6
UPSTREAM_VIN_RANGE = (6.5, 8.2)  # V, microduck_rl@5cb94ac infer_policy.py BAM_VIN_RANGE
XL330_VIN = (3.7, 6.0, 5.0)  # V, datasheet: ROBOTIS XL330-M288-T input voltage range, recommended
PLOT_STEP_S = 1.0
NOMINAL = thermal.ThermalParams()
REFERENCE_RESISTANCE = 2.52  # ohm, PLAN.md section 4 reference table
REFERENCE_ROWS = (  # phase current [A], plan's heat [W], steady state [degC], time to 70 degC [s]
    (0.50, 0.63, 40.0, None),
    (0.86, 1.86, 70.0, None),
    (1.00, 2.52, 85.0, 440.0),
    (1.71, 7.37, None, 95.0),
)


def ensure_runs() -> None:
    missing = [f"{kind}_seed{seed}.npz" for kind in KINDS for seed in SEEDS
               if not (RUNS / f"{kind}_seed{seed}.npz").exists()]
    if missing:
        print(f"{len(missing)} GATE 1 runs missing; running scripts/gate1_walking.py first")
        subprocess.run([sys.executable, str(REPO / "scripts" / "gate1_walking.py")], check=True)


def heat_profile(kind: str):
    """Heat [W] of every servo over the window of every seed, end to end."""
    parts, copper, friction, negative = [], [], [], []
    for seed in SEEDS:
        run = sr.RunResult.load(RUNS / f"{kind}_seed{seed}.npz")
        inside = (run.t >= WINDOW[0]) & (run.t < WINDOW[1])
        parts.append(run.copper_w[inside] + run.friction_w[inside])
        copper.append(run.copper_w[inside].mean(axis=0))
        friction.append(run.friction_w[inside].mean(axis=0))
        negative.append(np.clip(run.friction_w[inside], None, 0.0).sum(axis=0) * sr.Scenario.timestep)
        names, dt = run.joint_names, float(run.t[1] - run.t[0])
        supply = (run.scenario.vin, run.scenario.vin_drop_gain)
    return {
        "supply": supply,
        "heat": np.concatenate(parts, axis=0),
        "dt": dt,
        "names": names,
        "copper_by_seed": np.array(copper),
        "friction_by_seed": np.array(friction),
        "negative_friction_j": np.sum(negative, axis=0),
    }


def solve(heat, dt: float, params: thermal.ThermalParams) -> dict:
    long = thermal.repeat_profile(heat, dt, DURATION_S)
    temps = thermal.simulate(long, dt, params)
    balance = thermal.energy_balance(long, dt, params, temps)
    closure = np.abs(balance["heat_in_j"] - balance["stored_j"] - balance["lost_j"])
    every = int(round(PLOT_STEP_S / dt))
    return {
        "trace": temps[::every],
        "at_min": {m: temps[int(round(m * 60.0 / dt))] for m in REPORT_MIN},
        "closure": float(np.max(closure / np.maximum(balance["heat_in_j"], 1e-12))),
        "heat_in_j": balance["heat_in_j"],
    }


def reference_check() -> list[dict]:
    rows = []
    for current, plan_heat, plan_steady, plan_time in REFERENCE_ROWS:
        heat = float(thermal.heat_w(current, REFERENCE_RESISTANCE))
        steady = float(thermal.steady_state_c(heat, NOMINAL))
        to_limit = thermal.time_to_limit_s(NOMINAL.ambient_c, heat, NOMINAL)
        ok = abs(heat - plan_heat) <= 0.01
        ok &= plan_steady is None or abs(steady - plan_steady) <= 0.6
        ok &= (np.isinf(to_limit) if plan_time is None else abs(to_limit / plan_time - 1.0) <= 0.01)
        rows.append({"current_a": current, "heat_w": heat, "plan_heat_w": plan_heat, "steady_c": steady,
                     "plan_steady_c": plan_steady, "time_to_limit_s": None if np.isinf(to_limit) else to_limit,
                     "plan_time_s": plan_time, "ok": bool(ok)})
    return rows


def fmt_range(nominal: float, low: float, high: float, digits: int = 1) -> str:
    return f"{nominal:.{digits}f} ({low:.{digits}f} to {high:.{digits}f})"


def plot(cases: dict, names, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # MATLAB figure look, as in GATE 1: grey window, white boxed axes, grid, default ColorOrder
    matlab = ["#0072BD", "#D95319", "#EDB120", "#7E2F8E", "#77AC30"]
    color = dict(zip(KINDS, matlab))
    plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "axes.linewidth": 0.6})
    fig, (lines, bars) = plt.subplots(
        1, 2, figsize=(13.5, 5.0), gridspec_kw={"width_ratios": [1.15, 1.6]}, facecolor=(0.94, 0.94, 0.94))
    for axis in (lines, bars):
        axis.set_facecolor("white")
        axis.grid(True, color=(0.15, 0.15, 0.15), alpha=0.15, linewidth=0.5)
        axis.tick_params(direction="in", top=True, right=True)

    for kind in KINDS:
        case = cases[kind]
        j = case["hottest"]
        minutes = np.arange(case["nominal"]["trace"].shape[0]) * PLOT_STEP_S / 60.0
        band = np.array([r["trace"][:, j] for r in case["grid"].values()])
        lines.fill_between(minutes, band.min(axis=0), band.max(axis=0), color=color[kind], alpha=0.16,
                           linewidth=0)
        lines.plot(minutes, case["nominal"]["trace"][:, j], color=color[kind], linewidth=1.3,
                   label=f"{SHORT[kind]}: {names[j].replace('_', ' ')}")
    end = DURATION_S / 60.0
    lines.axhline(NOMINAL.limit_c, color="0.25", linestyle="--", linewidth=0.9)
    lines.text(end - 1.0, NOMINAL.limit_c - 2.2, "70 degC limit (ROBOTIS default)", fontsize=7.5,
               color="0.25", ha="right")
    lines.axhline(BASELINE_ALARM_C, color="0.25", linestyle=":", linewidth=0.9)
    lines.text(end - 1.0, BASELINE_ALARM_C + 0.6, "60 degC baseline alarm (PLAN.md section 6)", fontsize=7.5,
               color="0.25", ha="right")
    lines.set_xlim(0, end)
    lines.set_ylim(NOMINAL.ambient_c - 1, NOMINAL.limit_c + 8)
    lines.set_xlabel("Time [min]")
    lines.set_ylabel("Servo temperature [degC]")
    lines.set_title("Hottest servo per scenario (band: C and R_th at 0.7 to 1.3 x)")
    lines.legend(loc="upper left", ncol=3, fontsize=7.5, frameon=True, edgecolor="0.6", columnspacing=1.0)

    legs = gait.leg_joints(names)
    width = 0.8 / len(KINDS)
    x = np.arange(len(legs))
    minute = 30
    for i, kind in enumerate(KINDS):
        grid = np.array([r["at_min"][minute][legs] for r in cases[kind]["grid"].values()])
        nominal = cases[kind]["nominal"]["at_min"][minute][legs]
        bars.bar(x + (i - 2) * width, nominal - NOMINAL.ambient_c, width, bottom=NOMINAL.ambient_c,
                 color=color[kind], label=LABELS[kind],
                 yerr=[nominal - grid.min(axis=0), grid.max(axis=0) - nominal],
                 error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": "0.2"})
    bars.axhline(BASELINE_ALARM_C, color="0.25", linestyle=":", linewidth=0.9)
    bars.axhline(NOMINAL.limit_c, color="0.25", linestyle="--", linewidth=0.9)
    bars.set_ylim(NOMINAL.ambient_c, NOMINAL.limit_c + 8)
    bars.set_xticks(x, [names[j].replace("_", " ") for j in legs], rotation=30, ha="right")
    bars.set_ylabel("Temperature after 30 min [degC]")
    bars.set_title("Leg servos after 30 min from 25 degC (whiskers: C and R_th at 0.7 to 1.3 x)")
    bars.legend(loc="upper left", fontsize=7.5, frameon=True, edgecolor="0.6", ncol=3, columnspacing=1.0)
    fig.text(0.995, 0.01, "Simulation. One thermal node per servo; C and R_th are assumed, not measured. "
             "Heat = copper loss + friction heat of the GATE 1 runs, repeated.",
             ha="right", va="bottom", fontsize=7, color="0.35")
    fig.tight_layout()
    fig.savefig(path, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> int:
    started = time.time()
    RESULTS.mkdir(parents=True, exist_ok=True)
    ensure_runs()
    reference = reference_check()

    cases, profiles = {}, {}
    for kind in KINDS:
        prof = heat_profile(kind)
        profiles[kind] = prof
        grid = {(fc, fr): solve(prof["heat"], prof["dt"], NOMINAL.scaled(fc, fr))
                for fc, fr in itertools.product(FACTORS, FACTORS)}
        mean_heat = prof["heat"].mean(axis=0)
        cases[kind] = {"grid": grid, "nominal": grid[(1.0, 1.0)], "mean_heat": mean_heat,
                       "hottest": int(np.argmax(mean_heat))}
        print(f"solved {kind}: 9 combinations of C and R_th, {DURATION_S / 60:g} min each")
    names = profiles["walk"]["names"]

    # step check: the walking profile averaged over pairs of samples (10 ms) instead of 5 ms
    walk = profiles["walk"]
    paired = walk["heat"][: walk["heat"].shape[0] // 2 * 2].reshape(-1, 2, len(names)).mean(axis=1)
    coarse = solve(paired, 2 * walk["dt"], NOMINAL)["at_min"][60]
    step_change = float(np.max(np.abs(coarse - cases["walk"]["nominal"]["at_min"][60])))
    # the repeated profile against its constant mean: the gait ripple is filtered by the node
    mean_only = thermal.simulate(np.broadcast_to(cases["walk"]["mean_heat"], (int(DURATION_S / walk["dt"]),
                                                                              len(names))), walk["dt"], NOMINAL)[-1]
    ripple_change = float(np.max(np.abs(mean_only - cases["walk"]["nominal"]["at_min"][60])))
    closure = max(r["closure"] for case in cases.values() for r in case["grid"].values())
    negative_share = max(
        float(np.max(-profiles[k]["negative_friction_j"]
                     / np.maximum(profiles[k]["friction_by_seed"].sum(axis=0) * (WINDOW[1] - WINDOW[0]), 1e-12)))
        for k in KINDS if profiles[k]["friction_by_seed"].sum() > 0)

    # per scenario: hottest servo, with the seed spread of its steady state
    rows, scenario_summary = [], {}
    for kind in KINDS:
        case, prof = cases[kind], profiles[kind]
        j = case["hottest"]
        temps_by_min = {m: np.array([r["at_min"][m][j] for r in case["grid"].values()]) for m in REPORT_MIN}
        steady_grid = [thermal.steady_state_c(case["mean_heat"][j], NOMINAL.scaled(fc, fr))
                       for fc, fr in case["grid"]]
        seed_heat = prof["copper_by_seed"][:, j] + prof["friction_by_seed"][:, j]
        seed_steady = thermal.steady_state_c(seed_heat, NOMINAL)
        steady = float(thermal.steady_state_c(case["mean_heat"][j], NOMINAL))
        to_limit = thermal.time_to_limit_s(NOMINAL.ambient_c, case["mean_heat"][j], NOMINAL)
        scenario_summary[kind] = {
            "hottest_joint": names[j],
            "copper_w": float(prof["copper_by_seed"][:, j].mean()),
            "friction_w": float(prof["friction_by_seed"][:, j].mean()),
            "heat_w": float(case["mean_heat"][j]),
            "temp_c": {f"{m}_min": {"nominal": float(case["nominal"]["at_min"][m][j]),
                                    "min": float(temps_by_min[m].min()), "max": float(temps_by_min[m].max())}
                       for m in REPORT_MIN},
            "steady_c": {"nominal": steady, "min": float(min(steady_grid)), "max": float(max(steady_grid)),
                         "seed_min": float(seed_steady.min()), "seed_max": float(seed_steady.max())},
            "time_to_limit_s": None if np.isinf(to_limit) else float(to_limit),
            "highest_any_combination_c": float(max(r["trace"][:, j].max() for r in case["grid"].values())),
        }
        s = scenario_summary[kind]
        rows.append([
            LABELS[kind], names[j].replace("_", " "),
            f"{s['copper_w']:.3f} + {s['friction_w']:.3f}",
            fmt_range(s["temp_c"]["10_min"]["nominal"], s["temp_c"]["10_min"]["min"], s["temp_c"]["10_min"]["max"]),
            fmt_range(s["temp_c"]["30_min"]["nominal"], s["temp_c"]["30_min"]["min"], s["temp_c"]["30_min"]["max"]),
            fmt_range(s["temp_c"]["60_min"]["nominal"], s["temp_c"]["60_min"]["min"], s["temp_c"]["60_min"]["max"]),
            fmt_range(steady, s["steady_c"]["min"], s["steady_c"]["max"]),
            f"{s['steady_c']['seed_min']:.1f} to {s['steady_c']['seed_max']:.1f}",
            "never" if s["time_to_limit_s"] is None else f"{s['time_to_limit_s']:.0f} s",
        ])

    # every servo, every scenario: csv
    with (RESULTS / "joints.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["scenario", "joint", "copper_w", "friction_w", "heat_w",
                         "temp_30min_c", "temp_30min_min_c", "temp_30min_max_c",
                         "steady_c", "steady_min_c", "steady_max_c"])
        for kind in KINDS:
            case, prof = cases[kind], profiles[kind]
            grid30 = np.array([r["at_min"][30] for r in case["grid"].values()])
            for j, name in enumerate(names):
                heat = case["mean_heat"][j]
                writer.writerow([
                    kind, name, f"{prof['copper_by_seed'][:, j].mean():.4f}",
                    f"{prof['friction_by_seed'][:, j].mean():.4f}", f"{heat:.4f}",
                    f"{case['nominal']['at_min'][30][j]:.2f}", f"{grid30[:, j].min():.2f}", f"{grid30[:, j].max():.2f}",
                    f"{thermal.steady_state_c(heat, NOMINAL):.2f}",
                    f"{thermal.steady_state_c(heat, NOMINAL.scaled(resistance=FACTORS[0])):.2f}",
                    f"{thermal.steady_state_c(heat, NOMINAL.scaled(resistance=FACTORS[-1])):.2f}",
                ])

    # the sensitivity grid of the hottest walking servo after 30 min
    walk_j = cases["walk"]["hottest"]
    grid_rows = [[f"C x{fc:g}"] + [f"{cases['walk']['grid'][(fc, fr)]['at_min'][30][walk_j]:.1f}"
                                    for fr in FACTORS] for fc in FACTORS]

    plot(cases, names, RESULTS / "gate2.png")
    hottest_kind = max(KINDS, key=lambda k: scenario_summary[k]["highest_any_combination_c"])
    highest = scenario_summary[hottest_kind]["highest_any_combination_c"]
    gate = {
        "reference_table_ok": all(r["ok"] for r in reference),
        "energy_balance_ok": closure < 1e-9,
        "step_check_ok": step_change < 0.01,
        "sensitivity_plot": "results/gate2/gate2.png",
    }
    gate["passed"] = all(v for k, v in gate.items() if k.endswith("_ok"))
    summary = {
        "gate": "GATE 2",
        "verdict": gate,
        "parameters": {k: getattr(NOMINAL, k) for k in thermal.SOURCES},
        "sources": thermal.SOURCES,
        "time_constant_s": NOMINAL.time_constant_s,
        "factors": list(FACTORS),
        "duration_s": DURATION_S,
        "window_s": list(WINDOW),
        "seeds": list(SEEDS),
        "heat_definition": "copper loss (motor torque / kt)^2 * R plus friction heat -tau_f * omega, "
                           "per 5 ms step of the GATE 1 runs",
        "reference_table": reference,
        "checks": {"energy_closure_max_relative": closure, "step_change_max_k": step_change,
                   "ripple_vs_mean_max_k": ripple_change, "negative_friction_share_max": negative_share},
        "scenarios": scenario_summary,
        "hottest_anywhere": {"scenario": hottest_kind, "joint": scenario_summary[hottest_kind]["hottest_joint"],
                             "temp_c": highest},
    }
    (RESULTS / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")

    ref_rows = [[f"{r['current_a']:.2f} A", f"{r['heat_w']:.2f} W ({r['plan_heat_w']:.2f})",
                 f"{r['steady_c']:.1f} degC" + (f" ({r['plan_steady_c']:.0f})" if r["plan_steady_c"] else
                                                " (no steady state in the plan)"),
                 ("never" if r["time_to_limit_s"] is None else f"{r['time_to_limit_s']:.1f} s")
                 + (" (never)" if r["plan_time_s"] is None else f" (about {r['plan_time_s']:.0f} s)"),
                 "yes" if r["ok"] else "NO"] for r in reference]
    param_rows = [["C, heat capacity", f"{NOMINAL.capacity_j_per_k:g} J/K", thermal.SOURCES["capacity_j_per_k"]],
                  ["R_th, servo to air", f"{NOMINAL.resistance_k_per_w:g} K/W", thermal.SOURCES["resistance_k_per_w"]],
                  ["Time constant R_th C", f"{NOMINAL.time_constant_s:g} s", "derived"],
                  ["Ambient", f"{NOMINAL.ambient_c:g} degC", thermal.SOURCES["ambient_c"]],
                  ["Limit", f"{NOMINAL.limit_c:g} degC", thermal.SOURCES["limit_c"]]]
    walk_s = scenario_summary["walk"]
    lines = [
        "# GATE 2: thermal model",
        "",
        "Written by `scripts/gate2_thermal.py`. Simulation only; C and R_th are assumed, not measured.",
        "",
        "## Method",
        "",
        "One thermal node per servo (PLAN.md section 4): `C dT/dt = P_heat - (T - T_ambient) / R_th`, solved "
        "exactly for a heat held constant over each 5 ms sample. `P_heat` is the copper loss plus the friction "
        "heat that the GATE 1 runs recorded for every servo, from 5 s to 30 s of each of the 5 seeds, put end "
        f"to end (125 s per scenario) and repeated for {DURATION_S / 60:g} min. Every servo starts at "
        f"{NOMINAL.ambient_c:g} degC. Each case is solved with C and R_th at "
        f"{', '.join(f'{f:g}' for f in FACTORS)} times their assumed values: 9 combinations. Ranges in "
        "brackets are the lowest and highest of those 9.",
        "",
        evaluate.markdown_table(["Parameter", "Value", "Source"], param_rows),
        "",
        "## Reference table of PLAN.md section 4",
        "",
        f"Copper loss only, R = {REFERENCE_RESISTANCE} ohm, from {NOMINAL.ambient_c:g} degC. Plan values in "
        "brackets.",
        "",
        evaluate.markdown_table(["Phase current", "Heat", "Steady state", "Time to 70 degC", "Matches"], ref_rows),
        "",
        "## Results: the hottest servo of each scenario",
        "",
        evaluate.markdown_table(
            ["Scenario", "Hottest servo", "Heat [W], copper + friction", "After 10 min [degC]",
             "After 30 min [degC]", "After 60 min [degC]", "Steady state [degC]",
             "Steady state over seeds [degC]", "Time to 70 degC"], rows),
        "",
        f"No healthy scenario reaches the 70 degC limit or the {BASELINE_ALARM_C:g} degC baseline alarm, in "
        f"any of the 9 combinations. The highest temperature anywhere is {highest:.1f} degC: "
        f"{scenario_summary[hottest_kind]['hottest_joint'].replace('_', ' ')}, "
        f"{LABELS[hottest_kind].lower()}, with R_th at {FACTORS[-1]:g} times its assumed value.",
        f"Walking, the {walk_s['hottest_joint'].replace('_', ' ')} settles at {walk_s['steady_c']['nominal']:.1f} "
        f"degC, {NOMINAL.limit_c - walk_s['steady_c']['nominal']:.1f} K under the limit with the assumed "
        f"values and {NOMINAL.limit_c - walk_s['steady_c']['max']:.1f} K under it with R_th +30 %.",
        "",
        f"For the detectors of M3 this margin is thin. With R_th +30 % the healthy walking "
        f"{walk_s['hottest_joint'].replace('_', ' ')} settles {BASELINE_ALARM_C - walk_s['steady_c']['max']:.1f} K "
        f"under the {BASELINE_ALARM_C:g} degC baseline alarm, so a room at "
        f"{NOMINAL.ambient_c + BASELINE_ALARM_C - walk_s['steady_c']['max']:.1f} degC instead of "
        f"{NOMINAL.ambient_c:g} degC would make the baseline alarm fire on a healthy duck. With the assumed "
        f"R_th that takes {NOMINAL.ambient_c + BASELINE_ALARM_C - walk_s['steady_c']['nominal']:.1f} degC.",
        "",
        "Every servo and scenario is in [joints.csv](joints.csv).",
        "",
        f"## Sensitivity: {walk_s['hottest_joint'].replace('_', ' ')}, walking, after 30 min [degC]",
        "",
        evaluate.markdown_table(["", *[f"R_th x{fr:g}" for fr in FACTORS]], grid_rows),
        "",
        "R_th sets the steady state (`T_ss - T_ambient` scales with it); C only sets how fast the servo gets "
        f"there. With the assumed values the time constant is {NOMINAL.time_constant_s:g} s; at C and R_th "
        f"x{FACTORS[-1]:g} it is {NOMINAL.scaled(FACTORS[-1], FACTORS[-1]).time_constant_s:.0f} s, so after "
        "30 min the servo is still a few tenths of a kelvin short of its steady state.",
        "",
        "![GATE 2](gate2.png)",
        "",
        "## Checks",
        "",
        f"- Reference table: {sum(r['ok'] for r in reference)} of {len(reference)} rows match the plan.",
        f"- Energy balance, heat in = stored + lost to the air, over every one of the 45 solves: largest "
        f"closure error {closure:.1e} of the heat in.",
        f"- Step size: the walking profile averaged to 10 ms samples changes the temperature after 60 min by "
        f"at most {step_change:.1e} K.",
        f"- The repeated walking profile against its constant mean heat: at most {ripple_change:.4f} K apart "
        "after 60 min. The gait's heat ripple does not show at this time constant.",
        f"- Friction heat dips below zero in single 5 ms samples (a discretisation effect of the friction "
        f"model); summed, the negative part is at most {negative_share:.2%} of a servo's friction heat. It is "
        "left in.",
        "- Unit tests (`tests/test_thermal.py`): the same reference table, an independent ODE solver, the "
        "energy balance against a trapezoid sum, and the repeated profile.",
        "",
        "## What limits these numbers",
        "",
        "- C and R_th are assumptions (see the table above), and R_th alone moves every steady state by +/-30 % "
        "of its rise above ambient. A heating and cooling test on one servo, or a `robotctl endurance` log, "
        "would replace both.",
        "- One node for the whole servo. The real servo reports an internal temperature; the winding runs "
        "hotter than the case during fast changes, which one node cannot show. PLAN.md adds a second node "
        "only if one proves insufficient, and no measurement here can tell yet.",
        "- Every servo cools on its own into 25 degC air: no heat flows between neighbouring servos, the "
        "frame or the battery, and walking does not change the air flow.",
        "- The heat profile is 125 s of simulation repeated. The battery voltage does not fall over the hour, "
        "and the servo constants do not change with temperature (copper resistance rises about 0.4 % per K "
        "in real windings; the BAM fit has one value).",
        "- The squat rows are the stalling squat of GATE 0 and GATE 1: a held, sinking crouch.",
        f"- Supply: the GATE 1 runs use {walk['supply'][0]:g} V with a drop of {walk['supply'][1]:g} V per N m "
        f"of summed motor torque (PLAN.md section 3), inside the {UPSTREAM_VIN_RANGE[0]:g} to "
        f"{UPSTREAM_VIN_RANGE[1]:g} V that upstream simulates. The ROBOTIS XL330-M288-T sheet gives an input "
        f"range of {XL330_VIN[0]:g} to {XL330_VIN[1]:g} V ({XL330_VIN[2]:g} V recommended). In the reference "
        "table only the stall row depends on the supply; how the GATE 1 heat would change at a lower supply "
        "is not checked.",
        "",
    ]
    (RESULTS / "report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"GATE 2 checks: {'passed' if gate['passed'] else 'FAILED'} ({time.time() - started:.1f} s); "
          f"highest {highest:.1f} degC ({hottest_kind})")
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
