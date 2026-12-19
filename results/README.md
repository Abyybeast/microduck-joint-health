# Results

Every file here is written by a script in [scripts/](../scripts/), and these guides by `scripts/results_index.py`. Simulation only: the heat values are assumed, not measured, and nothing has been compared with a real robot.

| Step | Question | Result | Made by |
|---|---|---|---|
| [GATE 0](gate0/) | Does this simulation reproduce the knee heat of the standing and squat probe in PLAN.md section 3? | **Passed**: criterion: healthy squat knee heat within 15% of PLAN.md section 3 | `scripts/gate0_reproduce.py` |
| [GATE 1](gate1/) | Does the upstream walking policy walk forward here, and does walking heat the legs more than standing? | **Passed**: criteria: every walking seed: never tilts past 60 deg, at most 5% of the vertical floor force off the feet, speed along the heading >= 0.05 m/s, straight-line travel >= 1.0 m over the window; leg copper heat of the lowest walking seed >= 2 x that of the highest standing seed | `scripts/gate1_walking.py` |
| [GATE 2](gate2/) | Does one heat model per servo give sensible temperatures, and how far do they move when the assumed heat values change? | **Passed**: checks: reference table ok, energy balance ok, step check ok | `scripts/gate2_thermal.py` |
| [M3 tuning](m3/) | Where should each detector's alarm thresholds sit? Set on the tuning runs, never on the test runs. | **Tuned**: on the 140 tuning runs the residual detector caught 66 of 100 faults with 2 false alarms in 11.3 h | `scripts/m3_tune.py` |
| [GATE 3](gate3/) | On the test runs, does the model-based detector catch more faults than a plain 60 °C alarm without too many false alarms? | **Failed**: the model-based (residual) detector caught 90 of 150 faults, the plain 60 °C alarm 11; but the residual detector raised 20 false alarms in 12.4 h (1.61 per hour, limit 0.5) | `scripts/gate3_evaluate.py` |
| [GATE 3, noise x2](gate3/noise_x2/) | Does the GATE 3 result hold when the sensor noise is twice what was assumed? | **Breaks down**: with twice the sensor noise the residual detector caught 1 of 150 faults at 15.2 false alarms per hour; the 60 °C alarm still caught 11 | `scripts/gate3_evaluate.py` |

The tuning/test split itself is in [data/m3_split.json](../data/m3_split.json).
