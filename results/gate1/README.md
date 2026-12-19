# GATE 1: does the robot walk in the simulation?

**Question.** Does the upstream walking policy walk forward here, and does walking heat the legs more than standing?

**Result: Passed.** Criteria: every walking seed: never tilts past 60 deg, at most 5% of the vertical floor force off the feet, speed along the heading >= 0.05 m/s, straight-line travel >= 1.0 m over the window; leg copper heat of the lowest walking seed >= 2 x that of the highest standing seed.

Full report: [report.md](report.md). Made by `python scripts/gate1_walking.py`.

![GATE 1](gate1.png)

| File | What it holds |
|---|---|
| [`report.md`](report.md) | The report: standing, walking, turning and the squat on several seeds. |
| [`gate1.png`](gate1.png) | Trunk paths and leg heat of every run. |
| [`runs.csv`](runs.csv) | One row per run: speed, travel, tilt, falls and heat per leg joint. |
| [`summary.json`](summary.json) | Pass or fail per criterion and per seed, with the numbers behind them. |

[All results](../README.md). Simulation only: the heat values are assumed, not measured.
