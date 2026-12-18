# GATE 2: thermal model

Written by `scripts/gate2_thermal.py`. Simulation only; C and R_th are assumed, not measured.

## Method

One thermal node per servo (PLAN.md section 4): `C dT/dt = P_heat - (T - T_ambient) / R_th`, solved exactly for a heat held constant over each 5 ms sample. `P_heat` is the copper loss plus the friction heat that the GATE 1 runs recorded for every servo, from 5 s to 30 s of each of the 5 seeds, put end to end (125 s per scenario) and repeated for 60 min. Every servo starts at 25 degC. Each case is solved with C and R_th at 0.7, 1, 1.3 times their assumed values: 9 combinations. Ranges in brackets are the lowest and highest of those 9.

| Parameter | Value | Source |
|---|---|---|
| C, heat capacity | 13.5 J/K | estimate: 18 g (ROBOTIS XL330-M288-T datasheet) at an assumed 0.75 J/(g K); confirm with a heating and cooling test on one servo |
| R_th, servo to air | 24 K/W | estimate: about 42 cm^2 of case surface (20 x 34 x 26 mm, ROBOTIS) at an assumed h = 10 W/(m^2 K); confirm with the same test, or a robotctl endurance log |
| Time constant R_th C | 324 s | derived |
| Ambient | 25 degC | estimate: room temperature, configurable |
| Limit | 70 degC | datasheet: ROBOTIS XL330-M288-T, Temperature Limit(31) default 70 degC, 1 degC steps |

## Reference table of PLAN.md section 4

Copper loss only, R = 2.52 ohm, from 25 degC. Plan values in brackets.

| Phase current | Heat | Steady state | Time to 70 degC | Matches |
|---|---|---|---|---|
| 0.50 A | 0.63 W (0.63) | 40.1 degC (40) | never (never) | yes |
| 0.86 A | 1.86 W (1.86) | 69.7 degC (70) | never (never) | yes |
| 1.00 A | 2.52 W (2.52) | 85.5 degC (85) | 441.5 s (about 440 s) | yes |
| 1.71 A | 7.37 W (7.37) | 201.8 degC (no steady state in the plan) | 95.1 s (about 95 s) | yes |

## Results: the hottest servo of each scenario

| Scenario | Hottest servo | Heat [W], copper + friction | After 10 min [degC] | After 30 min [degC] | After 60 min [degC] | Steady state [degC] | Steady state over seeds [degC] | Time to 70 degC |
|---|---|---|---|---|---|---|---|---|
| Standing | right knee | 0.450 + 0.000 | 34.1 (31.5 to 37.1) | 35.7 (32.5 to 39.0) | 35.8 (32.5 to 39.0) | 35.8 (32.6 to 39.0) | 35.5 to 36.0 | never |
| Walking 0.3 m/s | right knee | 0.909 + 0.160 | 46.6 (40.6 to 54.0) | 50.6 (42.9 to 58.3) | 50.6 (42.9 to 58.3) | 50.7 (43.0 to 58.4) | 50.3 to 51.1 | never |
| Turning left 1.0 rad/s | right knee | 0.907 + 0.137 | 46.1 (40.2 to 53.3) | 49.9 (42.5 to 57.5) | 50.0 (42.5 to 57.6) | 50.0 (42.5 to 57.6) | 50.0 to 50.1 | never |
| Turning right 1.0 rad/s | right knee | 0.785 + 0.149 | 43.9 (38.6 to 50.3) | 47.3 (40.7 to 54.1) | 47.4 (40.7 to 54.1) | 47.4 (40.7 to 54.1) | 47.2 to 47.6 | never |
| Open-loop squat (gantry) | left knee | 0.965 + 0.002 | 44.7 (39.2 to 51.4) | 48.2 (41.3 to 55.3) | 48.3 (41.3 to 55.3) | 48.2 (41.2 to 55.2) | 48.2 to 48.3 | never |

No healthy scenario reaches the 70 degC limit or the 60 degC baseline alarm, in any of the 9 combinations. The highest temperature anywhere is 58.4 degC: right knee, walking 0.3 m/s, with R_th at 1.3 times its assumed value.
Walking, the right knee settles at 50.7 degC, 19.3 K under the limit with the assumed values and 11.6 K under it with R_th +30 %.

For the detectors of M3 this margin is thin. With R_th +30 % the healthy walking right knee settles 1.6 K under the 60 degC baseline alarm, so a room at 26.6 degC instead of 25 degC would make the baseline alarm fire on a healthy duck. With the assumed R_th that takes 34.3 degC.

Every servo and scenario is in [joints.csv](joints.csv).

## Sensitivity: right knee, walking, after 30 min [degC]

|  | R_th x0.7 | R_th x1 | R_th x1.3 |
|---|---|---|---|
| C x0.7 | 43.0 | 50.7 | 58.3 |
| C x1 | 43.0 | 50.6 | 57.9 |
| C x1.3 | 42.9 | 50.3 | 57.1 |

R_th sets the steady state (`T_ss - T_ambient` scales with it); C only sets how fast the servo gets there. With the assumed values the time constant is 324 s; at C and R_th x1.3 it is 548 s, so after 30 min the servo is still a few tenths of a kelvin short of its steady state.

![GATE 2](gate2.png)

## Checks

- Reference table: 4 of 4 rows match the plan.
- Energy balance, heat in = stored + lost to the air, over every one of the 45 solves: largest closure error 6.7e-11 of the heat in.
- Step size: the walking profile averaged to 10 ms samples changes the temperature after 60 min by at most 1.1e-06 K.
- The repeated walking profile against its constant mean heat: at most 0.0190 K apart after 60 min. The gait's heat ripple does not show at this time constant.
- Friction heat dips below zero in single 5 ms samples (a discretisation effect of the friction model); summed, the negative part is at most 0.81% of a servo's friction heat. It is left in.
- Unit tests (`tests/test_thermal.py`): the same reference table, an independent ODE solver, the energy balance against a trapezoid sum, and the repeated profile.

## What limits these numbers

- C and R_th are assumptions (see the table above), and R_th alone moves every steady state by +/-30 % of its rise above ambient. A heating and cooling test on one servo, or a `robotctl endurance` log, would replace both.
- One node for the whole servo. The real servo reports an internal temperature; the winding runs hotter than the case during fast changes, which one node cannot show. PLAN.md adds a second node only if one proves insufficient, and no measurement here can tell yet.
- Every servo cools on its own into 25 degC air: no heat flows between neighbouring servos, the frame or the battery, and walking does not change the air flow.
- The heat profile is 125 s of simulation repeated. The battery voltage does not fall over the hour, and the servo constants do not change with temperature (copper resistance rises about 0.4 % per K in real windings; the BAM fit has one value).
- The squat rows are the stalling squat of GATE 0 and GATE 1: a held, sinking crouch.
- Supply: the GATE 1 runs use 7.4 V with a drop of 0.1 V per N m of summed motor torque (PLAN.md section 3), inside the 6.5 to 8.2 V that upstream simulates. The ROBOTIS XL330-M288-T sheet gives an input range of 3.7 to 6 V (5 V recommended). In the reference table only the stall row depends on the supply; how the GATE 1 heat would change at a lower supply is not checked.
