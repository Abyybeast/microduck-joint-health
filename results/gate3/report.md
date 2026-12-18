# GATE 3: three detectors on the test split

190 test runs (seeds 2000 to 2189), never used for tuning. Sensor noise x1 of the estimate. Calibration: `results/m3/calibration.json` from `scripts/m3_tune.py`. 2 runs fell; their alarms after the fall are not counted.

## Criterion (fixed in docs/m3_design.md before the test runs were opened)

The residual detector beats the baseline when it detects more test faults at a false alarm rate no higher than the baseline's, or below 0.5 per hour.

Result: residual 90 detected at 1.61/h, baseline 11 at 0.08/h: **the residual does NOT beat the baseline**.

## All test runs

| Detector | Faults detected (95 % CI) | False alarms | Per hour (95 % CI) | Median delay [s] | 90th pct delay [s] | Joint right | Kind right | TTL median error [min] | TTL > 20 % late | TTL not given |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 11/150 (7 %; 4 % to 13 %) | 1 in 12.4 h | 0.08 (0.00 to 0.45) | 196 | 628 | 82 % of 11 | – | 2.5 | 11 % | 0 % |
| symmetry | 17/150 (11 %; 7 % to 17 %) | 0 in 12.4 h | 0.00 (0.00 to 0.30) | 20 | 162 | 23 % of 13 | – | 2.5 | 11 % | 0 % |
| residual | 90/150 (60 %; 52 % to 67 %) | 20 in 12.4 h | 1.61 (0.98 to 2.48) | 10 | 251 | 71 % of 62 | 42 % of 90 | 0.0 | 20 % | 48 % |

Delay: from onset to the first alarm that starts after it. Joint right: the joint named at that alarm, for single-joint faults. Kind right: the fault named, for the residual detector only. TTL: predicted time to 70 degC every 10 s while the truth is at most 30 min away.

## By fault kind

| Kind | baseline: detected, median delay | symmetry: detected, median delay | residual: detected, median delay |
|---|---|---|---|
| overload | 0/30, – s | 4/30, 22 s | 28/30, 10 s |
| friction | 1/30, 145 s | 3/30, 12 s | 19/30, 8 s |
| jam | 6/30, 177 s | 5/30, 14 s | 16/30, 4 s |
| backlash | 2/30, 502 s | 5/30, 27 s | 15/30, 13 s |
| poor_cooling | 2/30, 636 s | 0/30, – s | 12/30, 286 s |

## By severity

| Kind | Severity | baseline | symmetry | residual |
|---|---|---|---|---|
| overload | 50 g | 0/8 | 0/8 | 6/8 |
| overload | 150 g | 0/8 | 1/8 | 8/8 |
| overload | 200 g | 0/7 | 1/7 | 7/7 |
| overload | 300 g | 0/7 | 2/7 | 7/7 |
| friction | 1.5 x BAM friction | 0/10 | 1/10 | 5/10 |
| friction | 3 x BAM friction | 1/10 | 1/10 | 6/10 |
| friction | 5 x BAM friction | 0/10 | 1/10 | 8/10 |
| jam | 0.25 deg free travel each way | 2/10 | 2/10 | 7/10 |
| jam | 2 deg free travel each way | 3/10 | 2/10 | 6/10 |
| jam | 5 deg free travel each way | 1/10 | 1/10 | 3/10 |
| backlash | 4 deg total play | 0/10 | 0/10 | 1/10 |
| backlash | 8 deg total play | 1/10 | 3/10 | 6/10 |
| backlash | 12 deg total play | 1/10 | 2/10 | 8/10 |
| poor_cooling | 1.5 x R_th | 1/10 | 0/10 | 3/10 |
| poor_cooling | 1.75 x R_th | 0/10 | 0/10 | 3/10 |
| poor_cooling | 2 x R_th | 1/10 | 0/10 | 6/10 |

## By scenario (faults)

| Scenario | baseline: detected, median delay | symmetry: detected, median delay | residual: detected, median delay |
|---|---|---|---|
| stand | 0/30, – s | 0/30, – s | 11/30, 7 s |
| walk | 4/30, 320 s | 15/30, 20 s | 25/30, 10 s |
| turn_left | 3/30, 383 s | 0/30, – s | 25/30, 11 s |
| turn_right | 3/30, 159 s | 0/30, – s | 18/30, 7 s |
| squat | 1/30, 628 s | 2/30, 134 s | 11/30, 75 s |

## False alarms by scenario

| Scenario | baseline | symmetry | residual |
|---|---|---|---|
| stand | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) |
| walk | 1 in 2.5 h (0.41/h) | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) |
| turn_left | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 20 in 2.5 h (8.14/h) |
| turn_right | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) |
| squat | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) |

## Where the residual detector fails

False alarms (20):

| Run | At [s] | Joint | Channel | Label |
|---|---|---|---|---|
| test-079-turn_left-healthy | 167 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 181 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 198 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 217 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 237 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 260 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 283 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 308 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 337 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 367 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 401 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 437 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 476 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 522 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 573 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 634 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 711 | right_knee | thermal | poor_cooling |
| test-079-turn_left-healthy | 812 | right_knee | thermal | poor_cooling |
| test-100-turn_left-jam | 120 | neck_pitch | travel | jam |
| test-100-turn_left-jam | 219 | neck_pitch | travel | jam |

Missed faults (60):

| Run | Kind | Joint | Severity | Fell first |
|---|---|---|---|---|
| test-014-stand-friction | friction | right_hip_yaw | 1.5 |  |
| test-015-stand-friction | friction | left_hip_pitch | 3 |  |
| test-016-stand-friction | friction | right_knee | 5 |  |
| test-017-stand-friction | friction | right_ankle | 1.5 |  |
| test-018-stand-friction | friction | right_hip_roll | 3 |  |
| test-019-stand-friction | friction | left_hip_yaw | 5 |  |
| test-020-stand-jam | jam | left_hip_pitch | 0.25 |  |
| test-021-stand-jam | jam | right_hip_yaw | 2 |  |
| test-022-stand-jam | jam | right_knee | 5 |  |
| test-023-stand-jam | jam | right_ankle | 0.25 |  |
| test-024-stand-jam | jam | left_hip_roll | 2 |  |
| test-025-stand-jam | jam | left_hip_yaw | 5 |  |
| test-026-stand-backlash | backlash | right_hip_roll | 4 |  |
| test-030-stand-backlash | backlash | left_hip_yaw | 8 |  |
| test-032-stand-poor_cooling | poor_cooling | right_hip_yaw | 1.5 |  |
| test-033-stand-poor_cooling | poor_cooling | left_hip_yaw | 1.75 |  |
| test-035-stand-poor_cooling | poor_cooling | left_knee | 1.5 |  |
| test-036-stand-poor_cooling | poor_cooling | right_hip_roll | 1.75 |  |
| test-037-stand-poor_cooling | poor_cooling | left_ankle | 2 |  |
| test-062-walk-jam | jam | right_hip_yaw | 5 |  |
| test-065-walk-backlash | backlash | right_hip_yaw | 12 |  |
| test-066-walk-backlash | backlash | left_hip_roll | 4 |  |
| test-069-walk-backlash | backlash | left_ankle | 4 |  |
| test-072-walk-poor_cooling | poor_cooling | left_hip_roll | 1.5 |  |
| test-103-turn_left-backlash | backlash | left_hip_yaw | 4 |  |
| test-106-turn_left-backlash | backlash | right_hip_yaw | 4 |  |
| test-108-turn_left-poor_cooling | poor_cooling | right_ankle | 2 |  |
| test-109-turn_left-poor_cooling | poor_cooling | left_hip_pitch | 1.5 |  |
| test-110-turn_left-poor_cooling | poor_cooling | right_hip_yaw | 1.75 |  |
| test-131-turn_right-friction | friction | left_hip_pitch | 1.5 |  |
| test-136-turn_right-jam | jam | right_hip_yaw | 5 |  |
| test-139-turn_right-jam | jam | left_hip_yaw | 5 |  |
| test-140-turn_right-backlash | backlash | left_hip_pitch | 4 |  |
| test-143-turn_right-backlash | backlash | right_hip_roll | 4 |  |
| test-144-turn_right-backlash | backlash | left_ankle | 8 |  |
| test-146-turn_right-poor_cooling | poor_cooling | right_hip_roll | 1.5 |  |
| test-147-turn_right-poor_cooling | poor_cooling | right_hip_pitch | 1.75 |  |
| test-148-turn_right-poor_cooling | poor_cooling | left_hip_yaw | 2 |  |
| test-149-turn_right-poor_cooling | poor_cooling | left_ankle | 1.5 |  |
| test-150-turn_right-poor_cooling | poor_cooling | right_ankle | 1.75 |  |
| test-151-turn_right-poor_cooling | poor_cooling | right_hip_pitch | 2 |  |
| test-160-squat-overload | overload | trunk | 50 |  |
| test-164-squat-overload | overload | trunk | 50 |  |
| test-166-squat-friction | friction | right_hip_yaw | 3 |  |
| test-168-squat-friction | friction | left_hip_roll | 1.5 |  |
| test-169-squat-friction | friction | right_hip_pitch | 3 |  |
| test-171-squat-friction | friction | left_hip_yaw | 1.5 |  |
| test-172-squat-jam | jam | left_hip_roll | 2 |  |
| test-173-squat-jam | jam | right_hip_pitch | 5 |  |
| test-174-squat-jam | jam | right_hip_roll | 0.25 |  |
| test-175-squat-jam | jam | left_ankle | 2 |  |
| test-176-squat-jam | jam | left_hip_pitch | 5 |  |
| test-178-squat-backlash | backlash | left_hip_yaw | 8 |  |
| test-180-squat-backlash | backlash | right_hip_yaw | 4 |  |
| test-181-squat-backlash | backlash | right_knee | 8 |  |
| test-182-squat-backlash | backlash | right_ankle | 12 |  |
| test-183-squat-backlash | backlash | left_knee | 4 |  |
| test-184-squat-poor_cooling | poor_cooling | right_hip_yaw | 1.75 |  |
| test-186-squat-poor_cooling | poor_cooling | right_hip_roll | 1.5 |  |
| test-187-squat-poor_cooling | poor_cooling | left_hip_roll | 1.75 |  |

![GATE 3](gate3.png)

Made by `scripts/gate3_evaluate.py`. Every number above comes from `summary.json`, `runs.csv`, `alarms.csv` and `ttl.csv` in this folder.
