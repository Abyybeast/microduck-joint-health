# M3 design: faults, sensors, detectors, evaluation

Written before any tuning. The run split in `data/m3_split.json` is made by
`scripts/m3_make_split.py` and committed before `scripts/m3_tune.py` is run
(PLAN.md, M3: "Commit the split between tuning and test runs before tuning anything").

## Runs

One run is one scenario for 900 s of simulated time, driven exactly as in GATE 1:
velstand.onnx v11 for `stand`, `walk` (0.3 m/s), `turn_left` and `turn_right`
(1.0 rad/s), and the open-loop squat on the virtual gantry for `squat`. Every run has
upstream's BAM command delay, drawn from the run's seed.

A fault run is healthy until its onset (a whole second, drawn from 120 s to 300 s), then
the fault stays in force to the end. A run where the duck falls (trunk tilt over 60 deg)
stops 1 s after the fall; the fall time is stored.

Every run stores its fault type, joint, severity, onset time and seed (PLAN.md section 5),
and the draws that make the duck a unit of its own:

| What | Value | Source |
|---|---|---|
| Room temperature | uniform 18 to 32 degC | estimate: indoor room; the servos start at it (cold start at power-on) |
| Friction of each servo, healthy | its fitted BAM value times uniform 0.85 to 1.15 | estimate: unit-to-unit spread; no data, measure friction on several servos |
| C and R_th of each servo | nominal times uniform 0.85 to 1.15, each | estimate: unit-to-unit spread around the M2 estimates |

The detectors always use the nominal values. The spreads are what makes a healthy duck
differ from the model, so that a false alarm rate means something.

## Faults (PLAN.md section 5)

| Fault | Injection at onset | Severity |
|---|---|---|
| overload | point mass at the trunk centre of mass | 50 to 300 g |
| friction | every BAM friction magnitude of the joint times the factor, on top of the unit's own spread | x1.5 to x5 |
| jam | the joint can move only within +/- w of where it is at onset: a stiff joint limit (solref 0.01, the backlash class's) | w = 0.25 to 5 deg |
| backlash | range of `passive_<joint>_backlash` widened from upstream's 2 deg total play | 3 to 12 deg total |
| poor cooling | R_th of the servo times the factor from onset on; nothing changes in the physics | x1.5 to x2 |

Fault joints are drawn from the ten leg servos.

## Split (whole runs, never time samples)

| | Seeds | Severities |
|---|---|---|
| Tuning | 1000 to 1139 | overload 100, 250 g; friction x2, x4; jam 1, 4 deg; backlash 6, 10 deg; poor cooling x1.6, x1.9 |
| Test | 2000 to 2189 | overload 50, 150, 200, 300 g; friction x1.5, x3, x5; jam 0.25, 2, 5 deg; backlash 4, 8, 12 deg; poor cooling x1.5, x1.75, x2 |

Tuning: 8 healthy runs per scenario and 4 runs per fault type per scenario (140 runs).
Test: 8 healthy runs per scenario and 6 runs per fault type per scenario (190 runs).
No seed and no severity of the test set is used for tuning.

## What the robot sees (sensors.py)

Only what robotd reads from the bus, at the rates it reads them:

| Signal | Rate | Resolution | Noise | Source |
|---|---|---|---|---|
| joint position | 50 Hz | 2 pi / 4096 rad | uniform +/-0.001 rad | firmware: duck-control bus.rs; open data: microduck_rl training observation noise |
| joint velocity | 50 Hz | 0.229 rev/min | uniform +/-0.25 rad/s | firmware: bus.rs; open data: microduck_rl training observation noise |
| target | 50 Hz | exact | none | the daemon writes it |
| supply current magnitude | 50 Hz | 1 mA | uniform +/-5 mA | datasheet: XL330-M288 Present Current(126), 1 mA, measured at the input supply; firmware: bus.rs drops the sign; estimate: noise |
| supply voltage | 1 Hz | 0.1 V | none | datasheet: Present Input Voltage(144); firmware: robotd reads it once a second |
| temperature | 1 Hz | 1 degC, rounded | none | datasheet: Present Temperature(146); firmware: robotd reads it once a second |

The supply current comes from the motor model of M2: `I_supply = V_terminal * I_phase / V_in`,
with the sagged supply voltage BAM itself uses. No detector reads heat, friction, torque or
the true temperature.

## Detectors (detectors.py)

All three work on 1 s windows of the signals above and use only the past. Warm-up: no
alarm in the first 120 s. (The first design said 30 s. On the tuning split a healthy
standing duck still settles for about two minutes after it gets up: right knee current
77 mA at 2 s, 42 mA at 90 s; tracking error 283 to 205 mrad. Changed before the test
split was opened; fault onsets start at 120 s, so no fault falls in the warm-up.)
Per joint each gives a health score 0 to 100 (50 is the alarm level), a likely fault,
a confidence and a time to 70 degC, with the signals behind them.

1. **Baseline**: alarm when a servo reads 60 degC or more. Time to 70 degC: straight line
   through the last 120 s of readings.
2. **Symmetry**: left/right log ratio of the heat proxy `V_in * |I_supply|` and of the RMS
   tracking error, over a 30 s window, against the healthy ratio of that scenario (a
   healthy duck is not symmetric: GATE 1). On in `walk` and `squat`, off in turns and
   while standing (PLAN.md section 6 names straight walking and squats).
3. **Residual**: per joint, current, tracking error, travel and speed against the healthy
   fleet baseline of the scenario (EWMA, 20 s, in units of the healthy spread), the median
   current z of the ten leg servos (overload), and a thermal Kalman filter on the nominal
   servo model driven by the calibrated heat proxy, which estimates the heat the model
   does not explain; that heat is also compared with its healthy fleet spread, per joint,
   so a low-power joint is judged on its own scale. Time to 70 degC comes from the filter.
   The fault label comes from which channels crossed (rules in `ResidualDetector.run`);
   its confidence is the share of tuning detections with that label that were right.

Calibration (healthy baselines, the heat proxy factor of each joint, thresholds) uses
only what the robot sees on the tuning runs: readings and the run labels. Thresholds are
tuned on leave-one-run-out scores of the tuning runs (each run scored with baselines
fitted without it), starting just above every healthy value and lowered only to buy
tuning detections, within 0.3 false alarms per hour of tuning exposure
(`scripts/m3_tune.py`).

## Evaluation (evaluate.py, scripts/gate3_evaluate.py)

- False alarms per hour: rising edges of any alarm after the warm-up, in healthy runs and
  before onset in fault runs, per hour of that time.
- Detection: the first alarm that starts at or after onset; delay = its time minus onset.
- Joint identification: the joint of that alarm against the fault joint (overload has none).
- Time-to-limit error: every 10 s where the true servo will reach 70 degC within 30 min,
  predicted minus true time (the truth continues the run's last minute of heat when the
  run ends first).

The residual detector beats the baseline when it detects more test faults at a false
alarm rate no higher than the baseline's, or below 0.5 per hour. If it does not, GATE 3
says so.
