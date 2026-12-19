# microduck-joint-health

Condition monitoring for the 15 servos of the [Microduck](https://github.com/pollen-robotics/microduck)
robot: find the joint that is in trouble, say why, and estimate the time left before it overheats.

**Status: milestone M5 of [PLAN.md](PLAN.md). Simulation only.** The thermal parameters are
assumptions, nothing here has been compared with a real robot, and the main detector fails its own
false alarm criterion (GATE 3 below).

![Replay page, test run test-071: poor cooling in the right ankle](docs/media/replay_20s.gif)

*Replay of test run `test-071-walk-poor_cooling` (`site/`, data from `scripts/m4_export.py`). From
177 s the right ankle sheds heat half as well as it should (R_th x2). The residual detector names it
"poor cooling" 660 s later, from heat that the current cannot explain, while the servo reads 26 °C.
The 60 °C baseline alarm never fires in this run.*

## The problem

A servo that is wearing out still moves. Microduck walks on 15 ROBOTIS XL330 servos, and a joint
with more friction, a jam, play in its gears (backlash), poor cooling, or a robot carrying more than
it should (overload) keeps walking until the servo's own temperature limit stops it. The question
here: from the signals the robot already reads, at the resolution the XL330 reports them (position,
goal, velocity, current in 1 mA steps, input voltage in 0.1 V, temperature in whole degrees, once a
second), can a detector built on a model of each servo name the joint, and the kind of fault, early
and without false alarms? Everything runs in simulation, because no wear data from real ducks exists.

## Results (GATE 3)

From [results/gate3/report.md](results/gate3/report.md), written by `scripts/gate3_evaluate.py`: 190
test runs (seeds 2000 to 2189) that were never used for tuning, 150 of them with a fault. Thresholds
come from the 140 tuning runs only ([results/m3/tuning.md](results/m3/tuning.md)).

| Detector | Faults detected (95 % CI) | False alarms | Per hour (95 % CI) | Median delay | Joint right | Kind right |
|---|---|---|---|---|---|---|
| baseline (60 °C) | 11/150 (7 %; 4 % to 13 %) | 1 in 12.4 h | 0.08 (0.00 to 0.45) | 196 s | 82 % of 11 | – |
| symmetry (left vs right) | 17/150 (11 %; 7 % to 17 %) | 0 in 12.4 h | 0.00 (0.00 to 0.30) | 20 s | 23 % of 13 | – |
| residual (model based) | 90/150 (60 %; 52 % to 67 %) | 20 in 12.4 h | 1.61 (0.98 to 2.48) | 10 s | 71 % of 62 | 42 % of 90 |

**GATE 3 fails.** The criterion was fixed in [docs/m3_design.md](docs/m3_design.md) before any test
run was opened: the residual detector must detect more faults than the baseline at a false alarm rate
no higher than the baseline's, or below 0.5 per hour. It detects 90 against 11, at 1.61 false alarms
per hour.

Where it fails ([results/gate3/investigation.md](results/gate3/investigation.md), from
`scripts/gate3_investigate.py`):

- 18 of the 20 false alarms come from one healthy right knee (`test-079-turn_left-healthy`). Its
  thermal channel sits at its threshold for 772 s and switches the alarm on 18 times. Of 3,690 healthy
  servo stretches in both splits, it is the only one that reaches the threshold; the highest in the
  tuning runs reached 0.91 of it. Why this one unit sits so high is not settled. The other 2 false
  alarms are a neck travel residual before a jam. The replay page includes this run.
- The fault named is right for 42 % of detections; on the tuning split, friction and overload labels
  were never right ([results/m3/tuning.md](results/m3/tuning.md)).
- Detection by kind: overload 28/30, friction 19/30, jam 16/30, backlash 15/30, poor cooling 12/30.
  Backlash of 4 degrees is caught once in 10; standing and squatting runs hide most faults (11/30
  each).
- The residual detector's time to 70 °C is far too late once the limit is more than a few minutes
  away (bottom right of [gate3.png](results/gate3/gate3.png)), and it gives none in 48 % of samples.

Post hoc, not a gate result: with the thermal channel switched off, the residual detector catches
79/150 at 0.16 false alarms per hour on the same test runs. That variant was chosen after seeing them,
so it would need new test runs before anyone could call it better.

![GATE 3](results/gate3/gate3.png)

## Method

- **Simulation.** Upstream's MJCF of the duck in MuJoCo, with the BAM servo models (Rhoban) and
  upstream's walking policy `velstand.onnx` (v11). 330 runs of 900 s at 50 Hz in five scenarios:
  standing, walking at 0.3 m/s, turning left and right at 1.0 rad/s, and the squat
  (`scripts/m3_simulate.py`). The data set is in [data/m3_split.json](data/m3_split.json).
- **Heat.** One thermal node per servo (GATE 2 below): copper loss plus friction heat, C = 13.5 J/K
  and R_th = 24 K/W, both assumed.
- **What the detectors see.** `src/joint_health/sensors.py` turns each run into the bus signals at the
  XL330's resolutions with estimated noise, in 1 s windows. The true state is used for scoring only.
- **Faults.** Overload (50 to 300 g on the trunk), friction (x1.5 to x5 on every BAM friction term of
  a joint), jam (0.25 to 5 degrees of free travel each way), backlash (4 to 12 degrees of play) and
  poor cooling (R_th x1.5 to x2), each started at a random time. Every healthy servo differs from the
  next by a factor 0.85 to 1.15 on friction, C and R_th (an estimate of unit spread).
- **Split.** 140 tuning runs and 190 test runs, by whole run; the test severities include values never
  used in tuning. The GATE 3 criterion was fixed before any test run was opened
  ([docs/m3_design.md](docs/m3_design.md)).
- **Detectors** (`src/joint_health/detectors.py`). Baseline: an alarm at 60 °C as read. Symmetry: a
  joint against its mirror twin, on walking and squats only. Residual: smoothed z-scores of current,
  tracking error, travel and speed against a healthy baseline per scenario and joint; a thermal
  Kalman filter for heat the current cannot explain; a trunk load channel; and rules that name the
  fault. Thresholds tuned leave one run out on the tuning split, for at most 3 false alarms in its
  11.31 h of healthy exposure. No alarm in the first 120 s (warm-up).

## Limitations

- Simulation only. The heat capacity, the thermal resistance, the unit-to-unit spread and the sensor
  noise are estimates; none has been measured on a servo.
- The residual detector holds only for the noise it was tuned on. With twice the estimated sensor
  noise and the same calibration, it raises 189 false alarms in 12.4 h (15.2 per hour) and its alarm
  is already on when almost every fault starts, so it detects 1 of 150; the baseline is unchanged at
  11 ([results/gate3/noise_x2/report.md](results/gate3/noise_x2/report.md)). On a real duck its
  thresholds would have to be tuned on that duck's own healthy runs.
- One walking policy, which turns left on a straight command and loads the right knee more than the
  left (GATE 1). The squat is a stalling squat.
- Faults are injected as changes in the model (a friction factor, a travel stop, play, a mass,
  R_th). Real wear may look different.
- The fault labels are weak (above), and the time-to-limit forecast is not usable beyond a few
  minutes.
- The live web page and the console do not run the detectors; the replay page shows them on exported
  test runs.

## Replay page (M4)

`site/` is a static page that plays back seven exported test runs: the first healthy walking run, the
most severe walking run of each fault kind, and the healthy run with the most false alarms. A
schematic duck coloured by the health score of the chosen detector, plots of temperature as read,
supply current and the residual levels, the signals behind each score, and the alarm log with false
alarms marked. It works from the files in `site/` alone.

```sh
python -m http.server 8772 --directory site          # then http://localhost:8772
```

## What exists

- `src/joint_health/motor.py`: phase current, supply current and winding heat of the servo motor.
- `src/joint_health/sim_runner.py`: a headless run of the upstream robot model with the BAM servo
  models, in one of two modes: open loop on a virtual gantry that keeps the trunk upright without
  carrying weight (standing or a squat), or driven by an upstream ONNX policy with no gantry. Either
  mode can add upstream's BAM command delay, drawn from a seed.
- `src/joint_health/policies.py`: downloads a policy of the pinned upstream set and checks its sha256.
- `src/joint_health/gait.py`: heading, turn rate, speed along the heading, travel and falls.
- `src/joint_health/thermal.py`: one thermal node per servo (PLAN.md section 4), solved exactly for
  a heat held over each sample, with its energy balance and the time left before the 70 °C limit.
- `joint-health run` and `joint-health fetch-policy`: one run, and the policy download, from the
  command line.
- `scripts/gate0_reproduce.py`: reproduces the standing and squat probe of PLAN.md section 3.
- `scripts/gate1_walking.py`: records standing, walking, turning and the squat on several seeds.
- `scripts/gate2_thermal.py`: heats every servo for 60 minutes with the heat of the GATE 1 runs, with
  the heat capacity and thermal resistance at +/-30 %.
- `src/joint_health/live/`: one simulation that runs in real time and streams to the two screens
  below over a WebSocket, on `127.0.0.1:8770` by default.
- `src/joint_health/web/`: the live web page (Interactive and Report tabs).
- `src/joint_health/console/`: the desktop monitoring console (PySide6 and VTK).
- `tools/make_launcher.py`: writes the double-click launcher for the console.
- `src/joint_health/faults.py`, `dataset.py`: the five faults, the unit spread, and the M3 run set.
- `src/joint_health/sensors.py`, `detectors.py`, `pipeline.py`, `evaluate.py`, `tuning.py`: what the
  robot sees, the three detectors, scoring, and threshold tuning.
- `scripts/m3_make_split.py`, `m3_simulate.py`, `m3_tune.py`, `gate3_evaluate.py`,
  `gate3_investigate.py`: the M3 run set, its simulation, tuning, GATE 3 and its investigation.
- `scripts/m4_export.py` and `site/`: the replay page.
- `scripts/m5_capture.py`, `m5_video.py`, `m5_social.py`: footage, the explainer video and the README
  GIF, and the post images, built from the results files.

## GATE 0 result

`scripts/gate0_reproduce.py` writes [results/gate0/comparison.md](results/gate0/comparison.md).
In all six probe cases the knee heat is at most 3.1% from the plan (the criterion is 15% for the
healthy squat). The left/right ratio is within 2% of the plan, except with friction x5: 0.56 here
against 0.53 (+5%). Heat in that table is copper loss only, `(motor torque / kt)^2 * R`.

Three things in that report limit what the numbers mean:

- The probe squat is not a steady exercise. Left knee travel per 1 s cycle is 0.42 rad in the first
  cycle (the command is 0.4 rad), 0.17 rad in the seventh, and below 0.04 rad from t = 7 s on, while
  the duck keeps sinking. For 15 of the 20 s in the 2 s to 22 s window the knees hold a sinking
  crouch, and the mean heat is the mean of that transient.
- With friction x2, x3 or x5 on the left knee, that knee moves 0.004 to 0.007 rad per cycle on
  average from t = 2 s. The lower heat of the worn knee in those rows comes with a knee that is
  stuck.
- At +200 g the shanks rest on the floor and take 12.5% of the vertical force over the window. The
  gantry carries no weight, but it pushes the trunk sideways with up to 2.0 N (3.5 N at +200 g), and
  in the crouch of a 60 s run it holds the trunk with 0.59 N m on average at a tilt of up to 18.1
  degrees.

`scripts/check_bam_friction_ids.py` records a side finding about the upstream BAM controller
([results/gate0/bam_friction_ids.json](results/gate0/bam_friction_ids.json)).

## GATE 1 result

`scripts/gate1_walking.py` writes [results/gate1/report.md](results/gate1/report.md) and
[results/gate1/gate1.png](results/gate1/gate1.png). The duck runs upstream's walking policy
`velstand.onnx` (policy set v11) on `scene_backlash.xml` with no gantry, with the BAM command delay
of training, on 5 seeds of 30 s each, measured from t = 5 s to 30 s.

- Walking on a 0.3 m/s command, the duck moves at 0.158 m/s along its heading (0.157 to 0.159 over
  the seeds) and covers 3.50 to 3.64 m in a straight line. No seed falls, the largest tilt is 5.8
  degrees, and the feet carry all the vertical force.
- The ten leg servos produce 2.95 W of copper heat walking against 0.84 W standing. The lowest
  walking seed has 3.43 times the highest standing seed; the criterion, fixed before the batch, was
  2 times. GATE 1 is a go: walking is the main scenario, and the squat fallback of PLAN.md is not
  needed.
- Turning in place on a 1.0 rad/s command gives 0.53 rad/s to the left and -0.52 rad/s to the right,
  at 2.34 W and 2.31 W of leg heat.

What limits these numbers:

- Walking straight is not straight. With no turn command the duck turns left at 0.05 to 0.06 rad/s
  on every seed, and the paths in the figure bend to the left.
- The healthy legs are not symmetric under this policy. Standing, the right knee has 0.450 W of
  copper heat and the left 0.233 W, a left/right ratio of 0.52, while the feet carry 4.07 N and
  3.98 N and the two knee angles differ by 0.03 rad. The policy sets the right knee target to
  -0.234 rad and the left to -0.132 rad (right side mirrored), so the right knee motor pushes with
  0.149 N m against 0.107 N m. Why the policy loads the right knee more is not established here; no
  script in this repository measures where the weight sits under each foot. The ratio is 0.82
  walking, 0.65 turning left and 0.79 turning right.
  A healthy duck standing under this policy (0.52) looks like the GATE 0 squat with five times the
  friction on the left knee (0.56). A detector therefore cannot judge a joint against its mirror
  twin; it needs a healthy baseline per joint and per scenario.
- The squat is still the stalling squat of GATE 0. The knees stop following at t = 7 s (on one seed
  the left knee at 11 s), and over the window they move 0.021 to 0.022 rad per cycle against 0.4 rad
  commanded. The squat rows describe a held, sinking crouch on the gantry. The command delay barely
  changes it: 0.965 W on the left knee with the delay, 0.966 W without.
- One policy and one servo model. The runs use the production servo mix (metal gears on the hip
  pitches, knees and neck pitch), upstream's default. The v11 manifest describes the set's robot as
  `"servos": "xl330"` and does not say which servo mix the policy was trained with.

## GATE 2 result

`scripts/gate2_thermal.py` writes [results/gate2/report.md](results/gate2/report.md),
[results/gate2/gate2.png](results/gate2/gate2.png) and every servo in
[results/gate2/joints.csv](results/gate2/joints.csv). Each servo is one thermal node:
`C dT/dt = P_heat - (T - T_ambient) / R_th`, with C = 13.5 J/K and R_th = 24 K/W (time constant
324 s), 25 °C air and the ROBOTIS default limit of 70 °C. `P_heat` is the copper loss plus the
friction heat of the GATE 1 runs (5 seeds, 5 s to 30 s of each), put end to end and repeated for
60 minutes from 25 °C. Every case is solved with C and R_th at 0.7, 1.0 and 1.3 times their values;
ranges below are the lowest and highest of those 9 combinations.

- The model reproduces the reference table of PLAN.md section 4 (4 of 4 rows), the energy balance of
  every solve closes to 6.7e-11 of the heat in, and halving the time resolution changes nothing that
  shows (1.1e-06 K).
- The hottest servo is a knee in every scenario. Walking, the right knee takes 0.909 W of copper heat
  and 0.160 W of friction heat and settles at 50.7 °C (43.0 to 58.4 °C). Turning left it settles at
  50.0 °C (42.5 to 57.6), turning right at 47.4 °C (40.7 to 54.1). The left knee in the stalling squat
  settles at 48.2 °C (41.2 to 55.2), and standing the right knee at 35.8 °C (32.6 to 39.0).
- No healthy scenario reaches 70 °C, or the 60 °C baseline alarm of PLAN.md section 6, in any of the
  9 combinations. The highest temperature anywhere is 58.4 °C (walking, right knee, R_th +30 %).

What limits these numbers:

- C and R_th are assumptions: 18 g of servo at an assumed 0.75 J/(g K), and about 42 cm² of case at
  an assumed 10 W/(m² K). R_th alone moves every steady state by +/-30 % of its rise above ambient;
  C only changes how fast the servo gets there. A heating and cooling test on one servo would replace
  both.
- The margin to the baseline alarm is thin. With R_th +30 % the healthy walking right knee settles
  1.6 K under 60 °C, so a room at 26.6 °C instead of 25 °C would trip the baseline alarm on a healthy
  duck. With the assumed R_th that takes a 34.3 °C room.
- One node per servo: the winding and the case have one temperature, no heat flows between servos,
  the frame or the battery, the air does not move, and the servo constants do not change with
  temperature. The squat rows are the stalling squat of GATE 0 and GATE 1.
- The supply is above the servo's rating. The GATE 1 runs use 7.4 V (PLAN.md section 3), inside the
  6.5 to 8.2 V that upstream simulates; the ROBOTIS XL330-M288-T sheet gives 3.7 to 6.0 V, 5.0 V
  recommended. In the reference table only the stall row depends on the supply; how the GATE 1 heat
  would change at a lower supply is not checked.

## Setup

The upstream sources stay outside this repository, pinned to fixed commits. Python 3.12 and
[uv](https://docs.astral.sh/uv/) are assumed; no GPU, PyTorch or Warp is needed.

```sh
# 1. this repository, with the pinned upstream clone next to it
git clone https://github.com/pollen-robotics/microduck_rl.git ../upstream/microduck_rl
git -C ../upstream/microduck_rl checkout 5cb94acc14fdaeca0e0e2b20e076b18761db0aaf

# 2. the light environment
uv venv --python 3.12
uv pip install -e ".[sim,dev]"
uv pip install --no-deps "better-actuator-models @ git+https://github.com/Rhoban/bam.git@7aa9bb8c2d6d926fb60972e3de121893a3d7d6ec"

# 3. the walking policy, into cache/ (checked against its sha256, never committed)
uv run --no-sync joint-health fetch-policy
```

Set `MICRODUCK_RL_DIR` if the clone lives somewhere else. On Windows the runner works natively:
it supplies empty stand-ins for the two Unix-only modules that upstream's `infer_policy.py` imports
for its keyboard reader.

## Run

```sh
uv run --no-sync pytest                              # tests (the simulation tests need steps 1 to 3)
uv run --no-sync python scripts/gate0_reproduce.py   # GATE 0 report
uv run --no-sync python scripts/gate1_walking.py     # GATE 1 report, about a minute
uv run --no-sync python scripts/gate2_thermal.py     # GATE 2 report, from the GATE 1 runs, about 30 s
uv run --no-sync joint-health run --squat --friction left_knee=3 --out runs/worn.npz
uv run --no-sync joint-health run --policy --vx 0.3 --duration 20 --seed 1 --out runs/walk.npz
```

`--policy` without a file uses the pinned `velstand.onnx`. With a policy the command delay is on
unless `--no-command-delay` is given; `--vx`, `--vy` and `--wz` are the walking command.

Raw runs go to `runs/` as compressed `.npz` files and are not kept in Git. `results/` holds the
small summaries that the scripts write.

M3 to M5, in order (times from one run on the laptop used here):

```sh
uv run --no-sync python scripts/m3_simulate.py --workers 10   # 330 runs into runs/m3: 65 min, 2.9 GB
uv run --no-sync python scripts/m3_tune.py --workers 3        # thresholds into results/m3: 3 min
uv run --no-sync python scripts/gate3_evaluate.py             # GATE 3 into results/gate3
uv run --no-sync python scripts/gate3_investigate.py          # where the false alarms come from
uv run --no-sync python scripts/m4_export.py                  # the replay runs into site/data
```

`data/m3_split.json` is in Git and `scripts/m3_make_split.py` refuses to overwrite it. The first
`gate3_evaluate.py` turns every run into features and caches them in `runs/m3_features/`; later runs
take about 20 s. `--noise-scale 2` repeats GATE 3 with twice the estimated sensor noise.

Footage, video and post images (optional; the browser captures use Playwright's headless browser):

```sh
uv pip install -e ".[media]"
uv run --no-sync playwright install chromium-headless-shell
uv run --no-sync python scripts/m5_capture.py console --out media/raw/console --seconds 24 --fps 15
uv run --no-sync python scripts/m5_capture.py replay --out media/raw/replay_cooling --run test-071-walk-poor_cooling --step 4
uv run --no-sync python scripts/m5_video.py                   # media/video: the MP4 and the 20 s GIF
uv run --no-sync python scripts/m5_social.py                  # media/social: five 2400 x 1256 images
```

`scripts/m5_video.py` names the other captures it needs (live, replay_jam, replay_false).

## Live simulation: web page and console

Both screens read the same simulation, run by one server. The console joins a server that is
already running on its port, or starts one itself; the web page is served by that server either way.

```sh
uv pip install -e ".[sim,console]"                   # tornado, websockets, PySide6, PyVista
uv run --no-sync joint-health live --open            # server plus the web page in the browser
uv run --no-sync joint-health console                # desktop console (starts a server if none runs)
uv run --no-sync python tools/make_launcher.py       # writes "Microduck Joint Health.bat" and a .lnk
```

The web page, at `http://127.0.0.1:8770/`, is the bench:

- Operator: forward, sideways and turn commands as typed value and slider, or the keys of upstream's
  `infer_policy.py` (arrows, A and E, Space to stop), or a gamepad.
- Test sequences: stand, walk 0.3 m/s, turn 1.0 rad/s each way, and the GATE 1 cycle.
- Scenario: rows that add friction on one joint (a factor on every BAM friction term) or a mass on
  the trunk, each with a start time and a duration.
- Run settings: what drives the joints (policy or gantry), the BAM command delay and its seed, the
  supply, and the thermal model (heat capacity, thermal resistance, air temperature, Temperature
  Limit). Every row shows its source; the two thermal estimates are marked `*` and their sliders
  span the +/-30 % of GATE 2.
- A schematic of the collision boxes, plots of speed, turn rate, knee heat, knee torque and knee
  model temperature, CSV export of the run, and setup export and import. The status bar shows the
  hottest servo and its time to the limit at the heat of the last 5 s.
- Report tab: the GATE 0, GATE 1 and GATE 2 summaries from `results/`, as the scripts wrote them.

Every servo starts at the air temperature at each reset, and its thermal node is stepped exactly
with the copper and friction heat of each 5 ms step. A servo that passes the Temperature Limit raises
one alarm per crossing. The real XL330-M288-T at its default Shutdown(63) = 53 then turns its torque
off (ROBOTIS e-Manual); the simulation keeps the torque on, and the alarm says so.

The console is the operator's screen. It draws the duck from upstream's meshes, read at run time
from the local `microduck_rl` clone, and puts the six weight-bearing leg joints around it with their
model temperature and their copper heat over the last 1 s. Below it: the hottest servo against the
Temperature Limit, leg copper heat, speed, turn rate, tilt against the 60 degree fall threshold, the
share of floor force not going through the feet against GATE 1's 5 % limit, and the knee left/right
ratio. A rate or mean shows "–" until it has 5 s of data. The Joints page lists all 15 servos, with
temperature, steady state and time to the limit at the heat of the last 5 s, and charts of the
selected one; the Events page lists alarms, faults and commands, with a CSV export. Every command
shows whether the server accepted it.

`--operator-view` hides what only the simulation has (speed and the fault rows) and sets the
simulation to real time. The launcher opens the console that way. Faults can still be set from the
web page; the console then lists them as injected. `--page`, `--sequence` and `--screenshot` open a
page, start a sequence, and save the window to a PNG, for scripted checks.

The `.lnk` and the icon hold absolute paths of this machine, so they are not in Git; run
`tools/make_launcher.py` again on another machine. Without a console, the app logs to
`runs/console.log`.

## Licences

This project is Apache-2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE)). It loads
`pollen-robotics/microduck_rl` (Apache-2.0 code and MJCF) and `Rhoban/bam` (Apache-2.0) at run time
and copies neither. The STL meshes of `microduck_rl` are CC BY-NC-SA 4.0 and are not redistributed
here: the console loads them from the local clone when it starts and credits them on screen (duck
meshes by Pollen Robotics, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)),
and the web page draws a schematic of the collision boxes instead. The policy files of
`pollen-robotics/microduck-policies` are downloaded at setup into `cache/` and not redistributed;
their licence has not been checked. This is an independent project, not affiliated with Pollen
Robotics.
