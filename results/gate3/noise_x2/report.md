# GATE 3: three detectors on the test split

190 test runs (seeds 2000 to 2189), never used for tuning. Sensor noise x2 of the estimate. Calibration: `results/m3/calibration.json` from `scripts/m3_tune.py`. 2 runs fell; their alarms after the fall are not counted.

## Criterion (fixed in docs/m3_design.md before the test runs were opened)

The residual detector beats the baseline when it detects more test faults at a false alarm rate no higher than the baseline's, or below 0.5 per hour.

Result: residual 1 detected at 15.20/h, baseline 11 at 0.08/h: **the residual does NOT beat the baseline**.

## All test runs

| Detector | Faults detected (95 % CI) | False alarms | Per hour (95 % CI) | Median delay [s] | 90th pct delay [s] | Joint right | Kind right | TTL median error [min] | TTL > 20 % late | TTL not given |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 11/150 (7 %; 4 % to 13 %) | 1 in 12.4 h | 0.08 (0.00 to 0.45) | 196 | 628 | 82 % of 11 | – | 2.5 | 11 % | 0 % |
| symmetry | 16/150 (11 %; 7 % to 17 %) | 0 in 12.4 h | 0.00 (0.00 to 0.30) | 18 | 62 | 25 % of 12 | – | 2.5 | 11 % | 0 % |
| residual | 1/150 (1 %; 0 % to 4 %) | 189 in 12.4 h | 15.20 (13.11 to 17.53) | 0 | 0 | 100 % of 1 | 0 % of 1 | 0.0 | 21 % | 48 % |

Delay: from onset to the first alarm that starts after it. Joint right: the joint named at that alarm, for single-joint faults. Kind right: the fault named, for the residual detector only. TTL: predicted time to 70 degC every 10 s while the truth is at most 30 min away.

## By fault kind

| Kind | baseline: detected, median delay | symmetry: detected, median delay | residual: detected, median delay |
|---|---|---|---|
| overload | 0/30, – s | 4/30, 22 s | 0/30, – s |
| friction | 1/30, 145 s | 3/30, 12 s | 1/30, 0 s |
| jam | 6/30, 177 s | 5/30, 14 s | 0/30, – s |
| backlash | 2/30, 502 s | 4/30, 24 s | 0/30, – s |
| poor_cooling | 2/30, 636 s | 0/30, – s | 0/30, – s |

## By severity

| Kind | Severity | baseline | symmetry | residual |
|---|---|---|---|---|
| overload | 50 g | 0/8 | 0/8 | 0/8 |
| overload | 150 g | 0/8 | 1/8 | 0/8 |
| overload | 200 g | 0/7 | 1/7 | 0/7 |
| overload | 300 g | 0/7 | 2/7 | 0/7 |
| friction | 1.5 x BAM friction | 0/10 | 1/10 | 1/10 |
| friction | 3 x BAM friction | 1/10 | 1/10 | 0/10 |
| friction | 5 x BAM friction | 0/10 | 1/10 | 0/10 |
| jam | 0.25 deg free travel each way | 2/10 | 2/10 | 0/10 |
| jam | 2 deg free travel each way | 3/10 | 2/10 | 0/10 |
| jam | 5 deg free travel each way | 1/10 | 1/10 | 0/10 |
| backlash | 4 deg total play | 0/10 | 0/10 | 0/10 |
| backlash | 8 deg total play | 1/10 | 2/10 | 0/10 |
| backlash | 12 deg total play | 1/10 | 2/10 | 0/10 |
| poor_cooling | 1.5 x R_th | 1/10 | 0/10 | 0/10 |
| poor_cooling | 1.75 x R_th | 0/10 | 0/10 | 0/10 |
| poor_cooling | 2 x R_th | 1/10 | 0/10 | 0/10 |

## By scenario (faults)

| Scenario | baseline: detected, median delay | symmetry: detected, median delay | residual: detected, median delay |
|---|---|---|---|
| stand | 0/30, – s | 0/30, – s | 1/30, 0 s |
| walk | 4/30, 320 s | 15/30, 20 s | 0/30, – s |
| turn_left | 3/30, 383 s | 0/30, – s | 0/30, – s |
| turn_right | 3/30, 159 s | 0/30, – s | 0/30, – s |
| squat | 1/30, 628 s | 1/30, 8 s | 0/30, – s |

## False alarms by scenario

| Scenario | baseline | symmetry | residual |
|---|---|---|---|
| stand | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 37 in 2.5 h (14.93/h) |
| walk | 1 in 2.5 h (0.41/h) | 0 in 2.5 h (0.00/h) | 38 in 2.5 h (15.41/h) |
| turn_left | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 38 in 2.5 h (15.46/h) |
| turn_right | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 38 in 2.5 h (15.04/h) |
| squat | 0 in 2.5 h (0.00/h) | 0 in 2.5 h (0.00/h) | 38 in 2.5 h (15.18/h) |

## Where the residual detector fails

False alarms (189):

| Run | At [s] | Joint | Channel | Label |
|---|---|---|---|---|
| test-000-stand-healthy | 120 | trunk | speed | overload |
| test-001-stand-healthy | 120 | neck_pitch | speed | backlash |
| test-002-stand-healthy | 120 | right_knee | speed | backlash |
| test-003-stand-healthy | 120 | neck_pitch | speed | backlash |
| test-004-stand-healthy | 120 | left_hip_yaw | speed | backlash |
| test-005-stand-healthy | 120 | trunk | speed | overload |
| test-006-stand-healthy | 120 | head_yaw | speed | backlash |
| test-007-stand-healthy | 120 | right_hip_pitch | speed | backlash |
| test-008-stand-overload | 120 | right_ankle | speed | backlash |
| test-009-stand-overload | 120 | left_ankle | speed | backlash |
| test-010-stand-overload | 120 | right_hip_roll | speed | backlash |
| test-011-stand-overload | 120 | neck_pitch | speed | backlash |
| test-012-stand-overload | 120 | right_hip_roll | speed | backlash |
| test-013-stand-overload | 120 | left_hip_pitch | speed | backlash |
| test-014-stand-friction | 120 | neck_pitch | speed | backlash |
| test-015-stand-friction | 120 | left_ankle | speed | backlash |
| test-016-stand-friction | 120 | head_pitch | speed | backlash |
| test-018-stand-friction | 120 | head_yaw | speed | backlash |
| test-019-stand-friction | 120 | mouth | speed | backlash |
| test-020-stand-jam | 120 | neck_pitch | speed | backlash |
| test-021-stand-jam | 120 | right_knee | speed | backlash |
| test-022-stand-jam | 120 | head_yaw | speed | backlash |
| test-023-stand-jam | 120 | head_roll | speed | backlash |
| test-024-stand-jam | 120 | left_hip_pitch | speed | backlash |
| test-025-stand-jam | 120 | head_roll | speed | backlash |
| test-026-stand-backlash | 120 | right_hip_roll | speed | backlash |
| test-027-stand-backlash | 120 | left_hip_pitch | speed | backlash |
| test-028-stand-backlash | 120 | head_yaw | speed | backlash |
| test-029-stand-backlash | 120 | head_pitch | speed | backlash |
| test-030-stand-backlash | 120 | left_hip_pitch | speed | backlash |
| test-031-stand-backlash | 120 | left_hip_yaw | speed | backlash |
| test-032-stand-poor_cooling | 120 | trunk | speed | overload |
| test-033-stand-poor_cooling | 120 | left_ankle | speed | backlash |
| test-034-stand-poor_cooling | 120 | head_yaw | speed | backlash |
| test-035-stand-poor_cooling | 120 | mouth | speed | backlash |
| test-036-stand-poor_cooling | 120 | left_hip_yaw | speed | backlash |
| test-037-stand-poor_cooling | 120 | right_knee | speed | backlash |
| test-038-walk-healthy | 120 | mouth | speed | backlash |
| test-039-walk-healthy | 120 | mouth | speed | backlash |
| test-040-walk-healthy | 120 | mouth | speed | backlash |
| test-041-walk-healthy | 120 | mouth | speed | backlash |
| test-042-walk-healthy | 120 | mouth | speed | backlash |
| test-043-walk-healthy | 120 | mouth | speed | backlash |
| test-044-walk-healthy | 120 | mouth | speed | backlash |
| test-045-walk-healthy | 120 | mouth | speed | backlash |
| test-046-walk-overload | 120 | mouth | speed | backlash |
| test-047-walk-overload | 120 | mouth | speed | backlash |
| test-048-walk-overload | 120 | mouth | speed | backlash |
| test-049-walk-overload | 120 | mouth | speed | backlash |
| test-050-walk-overload | 120 | mouth | speed | backlash |
| test-051-walk-overload | 120 | mouth | speed | backlash |
| test-052-walk-friction | 120 | mouth | speed | backlash |
| test-053-walk-friction | 120 | mouth | speed | backlash |
| test-054-walk-friction | 120 | mouth | speed | backlash |
| test-055-walk-friction | 120 | mouth | speed | backlash |
| test-056-walk-friction | 120 | mouth | speed | backlash |
| test-057-walk-friction | 120 | mouth | speed | backlash |
| test-058-walk-jam | 120 | mouth | speed | backlash |
| test-059-walk-jam | 120 | mouth | speed | backlash |
| test-060-walk-jam | 120 | left_hip_yaw | speed | backlash |
| test-061-walk-jam | 120 | mouth | speed | backlash |
| test-062-walk-jam | 120 | mouth | speed | backlash |
| test-063-walk-jam | 120 | mouth | speed | backlash |
| test-064-walk-backlash | 120 | left_hip_yaw | speed | backlash |
| test-065-walk-backlash | 120 | mouth | speed | backlash |
| test-066-walk-backlash | 120 | mouth | speed | backlash |
| test-067-walk-backlash | 120 | mouth | speed | backlash |
| test-068-walk-backlash | 120 | left_hip_yaw | speed | backlash |
| test-069-walk-backlash | 120 | mouth | speed | backlash |
| test-070-walk-poor_cooling | 120 | mouth | speed | backlash |
| test-071-walk-poor_cooling | 120 | mouth | speed | backlash |
| test-072-walk-poor_cooling | 120 | mouth | speed | backlash |
| test-073-walk-poor_cooling | 120 | mouth | speed | backlash |
| test-074-walk-poor_cooling | 120 | mouth | speed | backlash |
| test-075-walk-poor_cooling | 120 | mouth | speed | backlash |
| test-076-turn_left-healthy | 120 | mouth | speed | backlash |
| test-077-turn_left-healthy | 120 | mouth | speed | backlash |
| test-078-turn_left-healthy | 120 | mouth | speed | backlash |
| test-079-turn_left-healthy | 120 | mouth | speed | backlash |
| test-080-turn_left-healthy | 120 | mouth | speed | backlash |
| test-081-turn_left-healthy | 120 | mouth | speed | backlash |
| test-082-turn_left-healthy | 120 | mouth | speed | backlash |
| test-083-turn_left-healthy | 120 | mouth | speed | backlash |
| test-084-turn_left-overload | 120 | mouth | speed | backlash |
| test-085-turn_left-overload | 120 | mouth | speed | backlash |
| test-086-turn_left-overload | 120 | mouth | speed | backlash |
| test-087-turn_left-overload | 120 | mouth | speed | backlash |
| test-088-turn_left-overload | 120 | mouth | speed | backlash |
| test-089-turn_left-overload | 120 | mouth | speed | backlash |
| test-090-turn_left-friction | 120 | mouth | speed | backlash |
| test-091-turn_left-friction | 120 | mouth | speed | backlash |
| test-092-turn_left-friction | 120 | mouth | speed | backlash |
| test-093-turn_left-friction | 120 | mouth | speed | backlash |
| test-094-turn_left-friction | 120 | mouth | speed | backlash |
| test-095-turn_left-friction | 120 | mouth | speed | backlash |
| test-096-turn_left-jam | 120 | mouth | speed | backlash |
| test-097-turn_left-jam | 120 | mouth | speed | backlash |
| test-098-turn_left-jam | 120 | mouth | speed | backlash |
| test-099-turn_left-jam | 120 | mouth | speed | backlash |
| test-100-turn_left-jam | 120 | mouth | speed | backlash |
| test-101-turn_left-jam | 120 | mouth | speed | backlash |
| test-102-turn_left-backlash | 120 | mouth | speed | backlash |
| test-103-turn_left-backlash | 120 | mouth | speed | backlash |
| test-104-turn_left-backlash | 120 | mouth | speed | backlash |
| test-105-turn_left-backlash | 120 | mouth | speed | backlash |
| test-106-turn_left-backlash | 120 | mouth | speed | backlash |
| test-107-turn_left-backlash | 120 | mouth | speed | backlash |
| test-108-turn_left-poor_cooling | 120 | mouth | speed | backlash |
| test-109-turn_left-poor_cooling | 120 | mouth | speed | backlash |
| test-110-turn_left-poor_cooling | 120 | mouth | speed | backlash |
| test-111-turn_left-poor_cooling | 120 | mouth | speed | backlash |
| test-112-turn_left-poor_cooling | 120 | mouth | speed | backlash |
| test-113-turn_left-poor_cooling | 120 | mouth | speed | backlash |
| test-114-turn_right-healthy | 120 | mouth | speed | backlash |
| test-115-turn_right-healthy | 120 | mouth | speed | backlash |
| test-116-turn_right-healthy | 120 | mouth | speed | backlash |
| test-117-turn_right-healthy | 120 | mouth | speed | backlash |
| test-118-turn_right-healthy | 120 | mouth | speed | backlash |
| test-119-turn_right-healthy | 120 | mouth | speed | backlash |
| test-120-turn_right-healthy | 120 | mouth | speed | backlash |
| test-121-turn_right-healthy | 120 | mouth | speed | backlash |
| test-122-turn_right-overload | 120 | mouth | speed | backlash |
| test-123-turn_right-overload | 120 | mouth | speed | backlash |
| test-124-turn_right-overload | 120 | mouth | speed | backlash |
| test-125-turn_right-overload | 120 | mouth | speed | backlash |
| test-126-turn_right-overload | 120 | mouth | speed | backlash |
| test-127-turn_right-overload | 120 | mouth | speed | backlash |
| test-128-turn_right-friction | 120 | mouth | speed | backlash |
| test-129-turn_right-friction | 120 | mouth | speed | backlash |
| test-130-turn_right-friction | 120 | mouth | speed | backlash |
| test-131-turn_right-friction | 120 | mouth | speed | backlash |
| test-132-turn_right-friction | 120 | mouth | speed | backlash |
| test-133-turn_right-friction | 120 | mouth | speed | backlash |
| test-134-turn_right-jam | 120 | mouth | speed | backlash |
| test-135-turn_right-jam | 120 | right_ankle | speed | backlash |
| test-136-turn_right-jam | 120 | mouth | speed | backlash |
| test-137-turn_right-jam | 120 | mouth | speed | backlash |
| test-138-turn_right-jam | 120 | mouth | speed | backlash |
| test-139-turn_right-jam | 120 | mouth | speed | backlash |
| test-140-turn_right-backlash | 120 | mouth | speed | backlash |
| test-141-turn_right-backlash | 120 | mouth | speed | backlash |
| test-142-turn_right-backlash | 120 | mouth | speed | backlash |
| test-143-turn_right-backlash | 120 | mouth | speed | backlash |
| test-144-turn_right-backlash | 120 | mouth | speed | backlash |
| test-145-turn_right-backlash | 120 | mouth | speed | backlash |
| test-146-turn_right-poor_cooling | 120 | mouth | speed | backlash |
| test-147-turn_right-poor_cooling | 120 | mouth | speed | backlash |
| test-148-turn_right-poor_cooling | 120 | mouth | speed | backlash |
| test-149-turn_right-poor_cooling | 120 | mouth | speed | backlash |
| test-150-turn_right-poor_cooling | 120 | mouth | speed | backlash |
| test-151-turn_right-poor_cooling | 120 | mouth | speed | backlash |
| test-152-squat-healthy | 120 | head_yaw | speed | backlash |
| test-153-squat-healthy | 120 | head_pitch | speed | backlash |
| test-154-squat-healthy | 120 | head_roll | speed | backlash |
| test-155-squat-healthy | 120 | left_hip_roll | speed | backlash |
| test-156-squat-healthy | 120 | head_roll | speed | backlash |
| test-157-squat-healthy | 120 | right_hip_roll | speed | backlash |
| test-158-squat-healthy | 120 | neck_pitch | speed | backlash |
| test-159-squat-healthy | 120 | right_hip_roll | speed | backlash |
| test-160-squat-overload | 120 | head_pitch | speed | backlash |
| test-161-squat-overload | 120 | neck_pitch | speed | backlash |
| test-162-squat-overload | 120 | right_knee | speed | backlash |
| test-163-squat-overload | 120 | head_roll | speed | backlash |
| test-164-squat-overload | 120 | head_pitch | speed | backlash |
| test-165-squat-overload | 120 | left_hip_pitch | speed | backlash |
| test-166-squat-friction | 120 | head_roll | speed | backlash |
| test-167-squat-friction | 120 | right_knee | speed | backlash |
| test-168-squat-friction | 120 | head_roll | speed | backlash |
| test-169-squat-friction | 120 | head_yaw | speed | backlash |
| test-170-squat-friction | 120 | mouth | speed | backlash |
| test-171-squat-friction | 120 | right_hip_yaw | speed | backlash |
| test-172-squat-jam | 120 | neck_pitch | speed | backlash |
| test-173-squat-jam | 120 | head_yaw | speed | backlash |
| test-174-squat-jam | 120 | head_yaw | speed | backlash |
| test-175-squat-jam | 120 | left_knee | speed | backlash |
| test-176-squat-jam | 120 | mouth | speed | backlash |
| test-177-squat-jam | 120 | right_knee | speed | backlash |
| test-178-squat-backlash | 120 | right_knee | speed | backlash |
| test-179-squat-backlash | 120 | right_hip_pitch | speed | backlash |
| test-180-squat-backlash | 120 | left_knee | speed | backlash |
| test-181-squat-backlash | 120 | left_hip_pitch | speed | backlash |
| test-182-squat-backlash | 120 | left_hip_pitch | speed | backlash |
| test-183-squat-backlash | 120 | head_roll | speed | backlash |
| test-184-squat-poor_cooling | 120 | right_hip_pitch | speed | backlash |
| test-185-squat-poor_cooling | 120 | left_hip_pitch | speed | backlash |
| test-186-squat-poor_cooling | 120 | left_hip_roll | speed | backlash |
| test-187-squat-poor_cooling | 120 | right_knee | speed | backlash |
| test-188-squat-poor_cooling | 120 | left_hip_roll | speed | backlash |
| test-189-squat-poor_cooling | 120 | right_hip_yaw | speed | backlash |

Missed faults (149):

| Run | Kind | Joint | Severity | Fell first |
|---|---|---|---|---|
| test-008-stand-overload | overload | trunk | 50 |  |
| test-009-stand-overload | overload | trunk | 150 |  |
| test-010-stand-overload | overload | trunk | 200 |  |
| test-011-stand-overload | overload | trunk | 300 |  |
| test-012-stand-overload | overload | trunk | 50 |  |
| test-013-stand-overload | overload | trunk | 150 |  |
| test-014-stand-friction | friction | right_hip_yaw | 1.5 |  |
| test-015-stand-friction | friction | left_hip_pitch | 3 |  |
| test-016-stand-friction | friction | right_knee | 5 |  |
| test-018-stand-friction | friction | right_hip_roll | 3 |  |
| test-019-stand-friction | friction | left_hip_yaw | 5 |  |
| test-020-stand-jam | jam | left_hip_pitch | 0.25 |  |
| test-021-stand-jam | jam | right_hip_yaw | 2 |  |
| test-022-stand-jam | jam | right_knee | 5 |  |
| test-023-stand-jam | jam | right_ankle | 0.25 |  |
| test-024-stand-jam | jam | left_hip_roll | 2 |  |
| test-025-stand-jam | jam | left_hip_yaw | 5 |  |
| test-026-stand-backlash | backlash | right_hip_roll | 4 |  |
| test-027-stand-backlash | backlash | left_hip_pitch | 8 |  |
| test-028-stand-backlash | backlash | left_ankle | 12 |  |
| test-029-stand-backlash | backlash | right_ankle | 4 |  |
| test-030-stand-backlash | backlash | left_hip_yaw | 8 |  |
| test-031-stand-backlash | backlash | right_knee | 12 |  |
| test-032-stand-poor_cooling | poor_cooling | right_hip_yaw | 1.5 |  |
| test-033-stand-poor_cooling | poor_cooling | left_hip_yaw | 1.75 |  |
| test-034-stand-poor_cooling | poor_cooling | right_knee | 2 |  |
| test-035-stand-poor_cooling | poor_cooling | left_knee | 1.5 |  |
| test-036-stand-poor_cooling | poor_cooling | right_hip_roll | 1.75 |  |
| test-037-stand-poor_cooling | poor_cooling | left_ankle | 2 |  |
| test-046-walk-overload | overload | trunk | 300 |  |
| test-047-walk-overload | overload | trunk | 50 |  |
| test-048-walk-overload | overload | trunk | 150 |  |
| test-049-walk-overload | overload | trunk | 200 |  |
| test-050-walk-overload | overload | trunk | 300 |  |
| test-051-walk-overload | overload | trunk | 50 |  |
| test-052-walk-friction | friction | right_hip_pitch | 3 |  |
| test-053-walk-friction | friction | left_knee | 5 | yes |
| test-054-walk-friction | friction | left_hip_roll | 1.5 |  |
| test-055-walk-friction | friction | left_ankle | 3 |  |
| test-056-walk-friction | friction | left_ankle | 5 |  |
| test-057-walk-friction | friction | right_hip_roll | 1.5 |  |
| test-058-walk-jam | jam | right_hip_pitch | 2 |  |
| test-059-walk-jam | jam | left_ankle | 5 |  |
| test-060-walk-jam | jam | right_hip_roll | 0.25 |  |
| test-061-walk-jam | jam | left_knee | 2 |  |
| test-062-walk-jam | jam | right_hip_yaw | 5 |  |
| test-063-walk-jam | jam | left_hip_pitch | 0.25 | yes |
| test-064-walk-backlash | backlash | right_hip_pitch | 8 |  |
| test-065-walk-backlash | backlash | right_hip_yaw | 12 |  |
| test-066-walk-backlash | backlash | left_hip_roll | 4 |  |
| test-067-walk-backlash | backlash | left_knee | 8 |  |
| test-068-walk-backlash | backlash | left_hip_roll | 12 |  |
| test-069-walk-backlash | backlash | left_ankle | 4 |  |
| test-070-walk-poor_cooling | poor_cooling | right_hip_pitch | 1.75 |  |
| test-071-walk-poor_cooling | poor_cooling | right_ankle | 2 |  |
| test-072-walk-poor_cooling | poor_cooling | left_hip_roll | 1.5 |  |
| test-073-walk-poor_cooling | poor_cooling | left_hip_pitch | 1.75 |  |
| test-074-walk-poor_cooling | poor_cooling | left_ankle | 2 |  |
| test-075-walk-poor_cooling | poor_cooling | right_knee | 1.5 |  |
| test-084-turn_left-overload | overload | trunk | 200 |  |
| test-085-turn_left-overload | overload | trunk | 300 |  |
| test-086-turn_left-overload | overload | trunk | 50 |  |
| test-087-turn_left-overload | overload | trunk | 150 |  |
| test-088-turn_left-overload | overload | trunk | 200 |  |
| test-089-turn_left-overload | overload | trunk | 300 |  |
| test-090-turn_left-friction | friction | right_ankle | 5 |  |
| test-091-turn_left-friction | friction | right_hip_pitch | 1.5 |  |
| test-092-turn_left-friction | friction | right_hip_yaw | 3 |  |
| test-093-turn_left-friction | friction | left_hip_pitch | 5 |  |
| test-094-turn_left-friction | friction | left_hip_roll | 1.5 |  |
| test-095-turn_left-friction | friction | left_hip_yaw | 3 |  |
| test-096-turn_left-jam | jam | right_hip_pitch | 5 |  |
| test-097-turn_left-jam | jam | left_ankle | 0.25 |  |
| test-098-turn_left-jam | jam | right_knee | 2 |  |
| test-099-turn_left-jam | jam | left_knee | 5 |  |
| test-100-turn_left-jam | jam | right_hip_roll | 0.25 |  |
| test-101-turn_left-jam | jam | left_hip_roll | 2 |  |
| test-102-turn_left-backlash | backlash | right_ankle | 12 |  |
| test-103-turn_left-backlash | backlash | left_hip_yaw | 4 |  |
| test-104-turn_left-backlash | backlash | right_hip_roll | 8 |  |
| test-105-turn_left-backlash | backlash | right_knee | 12 |  |
| test-106-turn_left-backlash | backlash | right_hip_yaw | 4 |  |
| test-107-turn_left-backlash | backlash | left_knee | 8 |  |
| test-108-turn_left-poor_cooling | poor_cooling | right_ankle | 2 |  |
| test-109-turn_left-poor_cooling | poor_cooling | left_hip_pitch | 1.5 |  |
| test-110-turn_left-poor_cooling | poor_cooling | right_hip_yaw | 1.75 |  |
| test-111-turn_left-poor_cooling | poor_cooling | left_hip_roll | 2 |  |
| test-112-turn_left-poor_cooling | poor_cooling | left_hip_yaw | 1.5 |  |
| test-113-turn_left-poor_cooling | poor_cooling | left_knee | 1.75 |  |
| test-122-turn_right-overload | overload | trunk | 150 |  |
| test-123-turn_right-overload | overload | trunk | 200 |  |
| test-124-turn_right-overload | overload | trunk | 300 |  |
| test-125-turn_right-overload | overload | trunk | 50 |  |
| test-126-turn_right-overload | overload | trunk | 150 |  |
| test-127-turn_right-overload | overload | trunk | 200 |  |
| test-128-turn_right-friction | friction | right_knee | 1.5 |  |
| test-129-turn_right-friction | friction | left_knee | 3 |  |
| test-130-turn_right-friction | friction | left_ankle | 5 |  |
| test-131-turn_right-friction | friction | left_hip_pitch | 1.5 |  |
| test-132-turn_right-friction | friction | right_hip_roll | 3 |  |
| test-133-turn_right-friction | friction | right_ankle | 5 |  |
| test-134-turn_right-jam | jam | left_hip_yaw | 0.25 |  |
| test-135-turn_right-jam | jam | right_ankle | 2 |  |
| test-136-turn_right-jam | jam | right_hip_yaw | 5 |  |
| test-137-turn_right-jam | jam | right_knee | 0.25 |  |
| test-138-turn_right-jam | jam | left_knee | 2 |  |
| test-139-turn_right-jam | jam | left_hip_yaw | 5 |  |
| test-140-turn_right-backlash | backlash | left_hip_pitch | 4 |  |
| test-141-turn_right-backlash | backlash | right_hip_pitch | 8 |  |
| test-142-turn_right-backlash | backlash | left_hip_pitch | 12 |  |
| test-143-turn_right-backlash | backlash | right_hip_roll | 4 |  |
| test-144-turn_right-backlash | backlash | left_ankle | 8 |  |
| test-145-turn_right-backlash | backlash | right_hip_pitch | 12 |  |
| test-146-turn_right-poor_cooling | poor_cooling | right_hip_roll | 1.5 |  |
| test-147-turn_right-poor_cooling | poor_cooling | right_hip_pitch | 1.75 |  |
| test-148-turn_right-poor_cooling | poor_cooling | left_hip_yaw | 2 |  |
| test-149-turn_right-poor_cooling | poor_cooling | left_ankle | 1.5 |  |
| test-150-turn_right-poor_cooling | poor_cooling | right_ankle | 1.75 |  |
| test-151-turn_right-poor_cooling | poor_cooling | right_hip_pitch | 2 |  |
| test-160-squat-overload | overload | trunk | 50 |  |
| test-161-squat-overload | overload | trunk | 150 |  |
| test-162-squat-overload | overload | trunk | 200 |  |
| test-163-squat-overload | overload | trunk | 300 |  |
| test-164-squat-overload | overload | trunk | 50 |  |
| test-165-squat-overload | overload | trunk | 150 |  |
| test-166-squat-friction | friction | right_hip_yaw | 3 |  |
| test-167-squat-friction | friction | left_knee | 5 |  |
| test-168-squat-friction | friction | left_hip_roll | 1.5 |  |
| test-169-squat-friction | friction | right_hip_pitch | 3 |  |
| test-170-squat-friction | friction | right_knee | 5 |  |
| test-171-squat-friction | friction | left_hip_yaw | 1.5 |  |
| test-172-squat-jam | jam | left_hip_roll | 2 |  |
| test-173-squat-jam | jam | right_hip_pitch | 5 |  |
| test-174-squat-jam | jam | right_hip_roll | 0.25 |  |
| test-175-squat-jam | jam | left_ankle | 2 |  |
| test-176-squat-jam | jam | left_hip_pitch | 5 |  |
| test-177-squat-jam | jam | right_ankle | 0.25 |  |
| test-178-squat-backlash | backlash | left_hip_yaw | 8 |  |
| test-179-squat-backlash | backlash | left_hip_roll | 12 |  |
| test-180-squat-backlash | backlash | right_hip_yaw | 4 |  |
| test-181-squat-backlash | backlash | right_knee | 8 |  |
| test-182-squat-backlash | backlash | right_ankle | 12 |  |
| test-183-squat-backlash | backlash | left_knee | 4 |  |
| test-184-squat-poor_cooling | poor_cooling | right_hip_yaw | 1.75 |  |
| test-185-squat-poor_cooling | poor_cooling | left_knee | 2 |  |
| test-186-squat-poor_cooling | poor_cooling | right_hip_roll | 1.5 |  |
| test-187-squat-poor_cooling | poor_cooling | left_hip_roll | 1.75 |  |
| test-188-squat-poor_cooling | poor_cooling | left_hip_pitch | 2 |  |
| test-189-squat-poor_cooling | poor_cooling | right_knee | 1.5 |  |

![GATE 3](gate3.png)

Made by `scripts/gate3_evaluate.py`. Every number above comes from `summary.json`, `runs.csv`, `alarms.csv` and `ttl.csv` in this folder.
