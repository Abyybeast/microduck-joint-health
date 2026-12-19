# GATE 2: does the heat model behave?

**Question.** Does one heat model per servo give sensible temperatures, and how far do they move when the assumed heat values change?

**Result: Passed.** Checks: reference table ok, energy balance ok, step check ok.

Full report: [report.md](report.md). Made by `python scripts/gate2_thermal.py`.

![GATE 2](gate2.png)

| File | What it holds |
|---|---|
| [`report.md`](report.md) | The report: method, checks, and temperatures after 30 minutes and at steady state. |
| [`gate2.png`](gate2.png) | Temperature of each joint with the assumed heat values raised and lowered. |
| [`joints.csv`](joints.csv) | One row per scenario and joint: heat in, temperature after 30 minutes and at steady state, with the low and high bounds. |
| [`summary.json`](summary.json) | The verdict, the assumed parameters and their sources, and every check. |

[All results](../README.md). Simulation only: the heat values are assumed, not measured.
