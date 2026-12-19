# GATE 3 investigation: why the residual detector failed

Diagnosis after the gate. The ablations are run on the test split, so they are not gate results: a variant picked from them needs fresh test runs before it can be called better.

## Where the false alarms come from

20 false alarms in 12.4 h (1.61/h), from 2 run and joint pairs. A false alarm counts each time the alarm switches on before the onset, so one marginal signal that crosses its threshold again and again counts many times.

| Run | Joint | False alarms |
|---|---|---|
| test-079-turn_left-healthy | right_knee | 18 |
| test-100-turn_left-jam | neck_pitch | 2 |

## The thermal channel on healthy servos, tuning vs test

The thermal channel compares each servo with the nominal thermal model (R_th 24 K/W). Healthy units differ by a factor 0.85 to 1.15 on R_th and C (an estimate, docs/m3_design.md). Steady excess: the mean heat of the joint x 24 K/W x (R_th factor - 1), how much warmer the unit runs than a nominal one with nothing wrong with it. Level: the channel statistic over its threshold, alarm at 1.

- Tuning: 1635 healthy unit stretches, 0 reach level 1, 0 spend 120 s or more at 0.9 or above.
- Test: 2055, 1 reach level 1, 1 spend 120 s or more at 0.9 or above.

Highest in tuning:

| Run | Joint | Max level | s at >= 0.9 | Crossings of 1 | R_th factor | C factor | Steady excess [K] |
|---|---|---|---|---|---|---|---|
| tuning-133-squat-backlash | right_knee | 0.91 | 15 | 0 | 1.103 | 0.858 | 2.58 |
| tuning-003-stand-healthy | left_hip_roll | 0.82 | 0 | 0 | 1.000 | 0.926 | 0.00 |
| tuning-015-stand-friction | left_hip_roll | 0.81 | 0 | 0 | 0.893 | 0.979 | -0.07 |
| tuning-054-walk-poor_cooling | left_hip_yaw | 0.79 | 0 | 0 | 1.049 | 0.989 | 0.03 |
| tuning-019-stand-jam | left_hip_roll | 0.79 | 0 | 0 | 1.022 | 1.002 | 0.01 |

Highest in test:

| Run | Joint | Max level | s at >= 0.9 | Crossings of 1 | R_th factor | C factor | Steady excess [K] |
|---|---|---|---|---|---|---|---|
| test-079-turn_left-healthy | right_knee | 1.11 | 772 | 18 | 1.147 | 0.876 | 4.10 |
| test-025-stand-jam | left_hip_roll | 0.82 | 0 | 0 | 0.971 | 0.940 | -0.02 |
| test-029-stand-backlash | left_hip_roll | 0.81 | 0 | 0 | 1.077 | 0.936 | 0.05 |
| test-029-stand-backlash | right_hip_roll | 0.80 | 0 | 0 | 1.118 | 0.948 | 0.06 |
| test-025-stand-jam | right_hip_roll | 0.80 | 0 | 0 | 1.083 | 0.932 | 0.04 |

The worst test unit (test-079-turn_left-healthy, right_knee) sits at its threshold for 772 s and crosses it 18 times. The tuning runs held no healthy unit that high, so the threshold was set without one.

The steady excess does not explain it alone: the warmest tuning unit (tuning-050-walk-backlash, right_knee, 4.27 K above nominal) peaks at level 0.00. The channel counts only heat above what the current explains, in units of the healthy spread of each scenario and joint (detectors.py), so the same excess weighs differently from one scenario to another. Why this one unit sits so high is not settled here.

## Each channel switched off in turn (test split, post hoc)

| Channel off | Faults detected | False alarms | Per hour | Runs with false alarms |
|---|---|---|---|---|
| none | 90/150 | 20 | 1.61 | 2 |
| current | 90/150 | 20 | 1.61 | 2 |
| track | 74/150 | 20 | 1.61 | 2 |
| travel | 87/150 | 18 | 1.45 | 1 |
| speed | 90/150 | 20 | 1.61 | 2 |
| thermal | 79/150 | 2 | 0.16 | 1 |
| load | 90/150 | 20 | 1.61 | 2 |

## What this points to (not tested)

- Learn each servo's own R_th and C during a commissioning run, instead of the nominal values. A real duck can do this once, standing, from its own temperature and current logs.
- Hold an alarm on until the level stays below the quiet share for a set time, so a marginal signal raises one alarm, not many.
- Either change needs new test runs (seeds the split has not used) before any claim.

Made by `scripts/gate3_investigate.py` from `investigation.json` in this folder.
