# Microduck Joint Health Monitor: project plan

Working repo name: `microduck-joint-health`
Owner: Afif Cahya Kautsar
Written 2026-12-18 against `microduck` @ `73e7e31` and `microduck_rl` @ `5cb94ac` (branch `develop`).

## Instructions for Claude Code

- Read this whole file first. Build one milestone at a time, in order, and stop at each **GATE** to show me the result.
- Chat with me in Indonesian. Code, UI text, plots, README and commits are in English.
- Write tests for the physics and the detectors before building the UI.
- Never open an issue or PR, or publish anything, without showing me the text and getting my OK.
- Every number in the README must come from a script in this repo. If a result is bad, report it as it is.
- If the upstream code no longer matches this plan, trust the code and tell me what changed.

## 1. Goal

Detect which of Microduck's 15 servos is in trouble, explain why, and estimate the time left before it overheats. Everything is simulated first; no robot is needed.

**One-line pitch:** condition monitoring, as used on refinery and fab equipment, applied to an open-source walking robot.

**Done when:**
1. One command runs a simulated duck, injects a fault, and produces a health report.
2. A public web page replays healthy and faulty runs.
3. The README compares the detector with a plain temperature alarm on unseen runs.
4. An issue is open upstream, with a small PR if the maintainers want it.

**Out of scope:** training policies, changing `robotd`, camera, navigation, claims about real robots.

## 2. What already exists upstream

| Fact | Where |
|---|---|
| Lifetime wear per servo: torque time, travel, charge, hottest, time at or above 60 °C, error trips, replacements | `microduck/duck-ipc-proto/src/vetbook.rs` |
| Live joints, targets, velocities, currents at 50 Hz (`robot.subscribe`) | `RobotState` in `duck-ipc-proto/src/lib.rs` |
| Health reports only the hottest servo, the max and the mean, not all 15 temperatures | `MotorThermal`, same file |
| Simulated temperature is a constant 32 °C | `NOMINAL_TEMP_C` in `microduck_rl/src/mjlab_microduck/sim/body_server.py` |
| Identified motor constants (`kt`, `R`, friction) | BAM package, `params/xl330/m6.json` and `params/xl330m288t-MG/m6.json` |

I found no tool that diagnoses or predicts servo trouble. Check again before starting.

### Trap 1: the simulator's current is not a current

`body_server.py` sends `abs(force) * 100` as `currents_ma`. Its comment says this is an uncalibrated stand-in. **Do not feed `duck-sim` currents into the thermal model.**

Use the BAM path in `scripts/infer_policy.py` instead. `load_mujoco_with_bam()` returns `(model, data, bam_ctrl, names)`. After `bam_ctrl.update()`, `data.ctrl` holds motor torque.

### Trap 2: two different currents

- **Phase current** `I = tau / kt` heats the winding.
- **Supply current** is about `|duty| * I`. According to BAM's docs, this is what the XL330 reports.

The difference is large: a standing knee has about 100 mA phase but only about 3 mA supply. On real robot data, use the energy balance `P_heat = V_in * I_supply - tau * omega`.

### Trap 3: a worn joint is not always a hot joint

See section 3. High friction can *lower* motor current, because friction helps hold the load. A temperature threshold alone will miss it.

## 3. Prototype results

A quick probe was run with MuJoCo 4.2.0 and BAM m6. A virtual gantry stabilised tilt and horizontal position but carried no weight. The squat was 1 Hz. These are orientation numbers, not validated results.

| Case | Left knee heat | Right knee heat | Left/right ratio |
|---|---|---|---|
| Standing | 0.029 W | 0.026 W | 1.09 |
| Squat, healthy | 0.782 W | 0.762 W | 1.03 |
| Squat, left knee friction x2 | 0.693 W | 0.771 W | 0.90 |
| Squat, left knee friction x3 | 0.599 W | 0.724 W | 0.83 |
| Squat, left knee friction x5 | 0.181 W | 0.341 W | 0.53 |
| Squat, +200 g on trunk | 1.378 W | 1.332 W | 1.03 |

What this means for the design:
- Standing barely heats a servo. Test scenarios need motion.
- Overload raises heat in both legs. Friction shows up as left/right asymmetry.
- So the detector must compare measurements with a model, not only with a limit.

Walking was **not** tested, because the policy files could not be downloaded in that environment. Milestone 1 closes this gap.

## 4. Physics

Start with one thermal node per servo:

```
P_heat = I_phase^2 * R + P_friction
C * dT/dt = P_heat - (T - T_ambient) / R_th
T_ss = T_ambient + P_heat * R_th
time_to_limit = -R_th * C * ln(1 - (T_limit - T) / (T_ss - T))     only if T_ss > T_limit
```

| Parameter | Value | Status |
|---|---|---|
| `R`, metal-gear servo | 2.524 ohm | BAM fit (an effective value) |
| `R`, plastic-gear servo | 2.811 ohm | BAM fit (an effective value) |
| `kt`, metal / plastic | 0.353 / 0.366 Nm/A | BAM fit (an effective value) |
| Mass / size | 18 g / 20 x 34 x 26 mm | ROBOTIS e-Manual |
| `T_limit` | 70 °C | ROBOTIS default temperature limit |
| `C` | 13.5 J/K | **Assumption**: 18 g at 0.75 J/(g K) |
| `R_th` | 24 K/W | **Assumption**: about 42 cm^2 of surface, h = 10 W/(m^2 K) |
| `T_ambient` | 25 °C | Assumption, configurable |

Metal-gear joints: both hip pitches, both knees, neck pitch. The other 10 are plastic-gear.

Reference values for unit tests (copper loss only, `R = 2.52`, start at 25 °C):

| Phase current | Heat | Steady state | Time to 70 °C |
|---|---|---|---|
| 0.50 A | 0.63 W | 40 °C | never |
| 0.86 A | 1.86 W | about 70 °C | borderline |
| 1.00 A | 2.52 W | 85 °C | about 440 s |
| 1.71 A (stall at the 1 A supply limit, 7.4 V) | 7.37 W | does not reach steady state | about 95 s |

`C` and `R_th` are the weakest part of the project. Run every headline result at +/-30% on both and show the spread. Add a second node (winding and case) only if one node proves insufficient.

## 5. Faults

| Fault | How to inject it | Expected sign |
|---|---|---|
| Overload | Add 50 to 300 g to the trunk | Heat rises in both legs |
| Gear friction | Multiply the joint's BAM friction terms by 1.5 to 5 | Asymmetry, changed tracking error |
| Jam | Hold the joint against a stop | Fast heating, high error, no motion |
| Backlash | Widen the `passive_<joint>_backlash` range | Position and velocity residual |
| Poor cooling | Multiply `R_th` by 1.5 to 2 | Temperature above the model at normal current |

Each run stores its fault type, joint, severity, onset time and random seed.

## 6. Detectors

Build all three and compare them on the same runs:

1. **Baseline:** alarm when temperature reaches 60 °C.
2. **Symmetry:** left/right ratio of heat and tracking error over a sliding window. Valid for straight walking and squats; switch it off during turns.
3. **Model residual:** measured minus expected current and temperature, accumulated with CUSUM or EWMA.

Output per joint: health score 0 to 100, likely fault, confidence, and time to 70 °C. A score must always show the signals behind it.

**Evaluation rules**
- Tune thresholds on healthy runs plus a tuning set of faults. Report on separate seeds **and** severities not used for tuning.
- Split by whole run, never by time sample.
- Report detection rate, false alarms per hour, delay after onset, joint identification accuracy, and time-to-limit error.
- Detectors may only use signals a real robot exposes: joints, targets, velocities, supply current, temperature, voltage, IMU. Never use simulator ground truth.
- Add sensor noise and 1 °C temperature rounding, as on the real servo.

## 7. Repository layout

```
microduck-joint-health/
  README.md  LICENSE (Apache-2.0)  NOTICE  pyproject.toml
  src/joint_health/
    thermal.py      RC model and time-to-limit
    motor.py        torque, phase current, supply current, heat
    sim_runner.py   headless BAM simulation, gantry, scenarios
    faults.py       fault injection
    sensors.py      noise, rounding, observable signals only
    detectors.py    baseline, symmetry, residual
    evaluate.py     metrics and tables
    cli.py          run / inject / evaluate / export
  web/              static replay dashboard
  tests/  docs/  results/ (small CSV, JSON and figures only)
```

Keep upstream repos outside this one, pinned to the commits above. A light install is enough: Python 3.12, `mujoco`, `numpy`, `onnxruntime`, `scipy`, `matplotlib`, `colorama`, and BAM from its pinned branch `xl330m288t-mg-rl`, installed with `--no-deps`. The probe needed no PyTorch, Warp or GPU.

## 8. Milestones

Estimate: 3 to 4 weeks part-time, starting after the last exam on 2026-12-29.

### M0: Setup and reproduction (1 to 2 days)
- Create the repo, CI and the light environment.
- Write the headless runner and reproduce the standing and squat cases from section 3.
- Gantry used by the probe, at a 5 ms step: force `-60*xy - 6*v_xy`; torque `2.0 * cross(up, z) - 0.05 * omega`. Squat offset `k = 0.1*(1 - cos(2*pi*t))` rad: hip pitch `-k`, knee `+2k`, ankle `-k` on the left, mirrored on the right. Scene `scene_backlash.xml`, `HOME_POSE`, 7.4 V, voltage drop gain 0.1; average from t = 2 s to 22 s.

**GATE 0:** healthy squat knee heat within 15% of section 3, or the difference explained.

### M1: Walking data (3 to 4 days)
- Download `velstand.onnx` from `pollen-robotics/microduck-policies`, version `v11`. Do not commit it.
- Run it headless by reusing `PolicyInference`. Use `scene_backlash.xml`: upstream notes say this policy does not walk on the scene without backlash.
- Record standing, straight walking, turning and squatting for several seeds.

**GATE 1, go or no-go:** the duck must truly travel forward, and walking must load the leg joints clearly more than standing. If walking fails after 2 days, use the squat as the main scenario and say so in the README.

### M2: Thermal model (3 days)
- Implement section 4 with unit tests against the reference table and an energy balance check.
- Simulate 30 or more minutes by repeating a measured heat profile, not by running 30 minutes of physics.

**GATE 2:** tests pass and the +/-30% sensitivity plot is ready.

### M3: Faults and detectors (5 to 6 days)
- Implement the faults, then the detectors, then the evaluation.
- Commit the split between tuning and test runs before tuning anything.

**GATE 3:** a results table for all three detectors, including where they fail. If the residual detector does not beat the baseline, report that and investigate before building the UI.

### M4: Dashboard (4 days)
- A static page that replays exported JSON, hosted on GitHub Pages.
- MATLAB-style look: light grey figure window, white axes, boxed plots, grid, default MATLAB line colours.
- Contents: a simple schematic duck coloured by joint health, time plots (temperature, current, residual), an alarm log, and a healthy/faulty selector.
- Label visible on the page: "Simulation. Thermal parameters are assumed, not measured."

**GATE 4:** works on laptop and phone, with no console errors.

### M5: Publish and contribute (3 days)
- README: problem, 20-second GIF, results table, method, limitations, how to run.
- Draft the upstream issue and LinkedIn post for my review.

## 9. Upstream contribution

The repos had 92 and 49 open PRs on 2026-12-18, so open an issue first and keep the change small.

**Proposal for `microduck_rl`:** an optional `--thermal` flag for `duck-body` that replaces the constant in `slow_sensors()` with the RC model. The default stays unchanged. Benefit: `robotctl health` and the vet book's hot-time counter can be exercised in simulation.

Be open about the main objection: the maintainers chose not to turn simulated torque into amps. The proposal must explain that the heat is an estimate and that the parameters need real data. Ask whether anyone can share a `robotctl endurance` log; it includes the hottest and mean servo temperature, which would help calibrate `R_th` and `C`.

Target branch: `develop`. For AI-assisted commits, the main repo asks for the trailer `Assisted-by:`, not `Co-Authored-By:`.

## 10. Licences

- Upstream code and MJCF files: Apache-2.0. Keep notices for anything copied.
- Upstream STL meshes: CC BY-NC-SA 4.0. Do not put them in this repo or the web page; draw a simple schematic instead.
- A video showing the meshes must credit Pollen Robotics and link to the licence.
- Policy files: licence not checked. Download them at setup and do not redistribute them.

## 11. Machines and disk space

- **Mac mini (main):** simulation and batch runs. Upstream supports macOS.
- **Laptop (Windows):** dashboard and writing. `infer_policy.py` imports `termios`, so it does not run on native Windows; use WSL2 if needed.
- Share code through GitHub. Keep clones, `.venv`, `runs/`, `cache/` and `renders/` out of Syncthing and out of Git.
- Store raw runs as compressed `.npz`. After each evaluation, keep the summaries and delete raw runs that can be regenerated from a seed.
- Encode video frames, check the video, then delete the frames.
- At the end of each milestone, list leftover temp files and their sizes on both machines, and ask before deleting.

## 12. Main risks

| Risk | Response |
|---|---|
| The policy does not walk in the headless runner | GATE 1 fallback: squat |
| Assumed thermal parameters are wrong | Sensitivity range, clear label, request real logs |
| The detector only works on its own simulator | Unseen seeds and severities, noise, robot-visible signals only |
| Upstream does not answer | The project stands alone |
| Scope grows | Nothing new before M5 is done |

## First prompt to paste

> Read PLAN.md completely. Check that the upstream facts in section 2 still hold, tell me anything that changed, then start M0 only. Stop at GATE 0 and show me the comparison table. Reply in Indonesian.
