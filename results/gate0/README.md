# GATE 0: does the simulation match the plan's probe?

**Question.** Does this simulation reproduce the knee heat of the standing and squat probe in PLAN.md section 3?

**Result: Passed.** Criterion: healthy squat knee heat within 15% of PLAN.md section 3.

Full report: [comparison.md](comparison.md). Made by `python scripts/gate0_reproduce.py`.

| File | What it holds |
|---|---|
| [`comparison.md`](comparison.md) | The report: the six probe cases next to the plan's numbers. |
| [`comparison.csv`](comparison.csv) | The same table as data: heat per knee, the plan's value and the difference, per case. |
| [`summary.json`](summary.json) | Pass or fail, the criterion, software versions and the time-step check. |
| [`bam_friction_ids.json`](bam_friction_ids.json) | Side check by `scripts/check_bam_friction_ids.py`: how BAM finds the joint friction force. |

[All results](../README.md). Simulation only: the heat values are assumed, not measured.
