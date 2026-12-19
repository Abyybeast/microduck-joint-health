# M3: alarm thresholds, set on the tuning runs only

**Question.** Where should each detector's alarm thresholds sit? Set on the tuning runs, never on the test runs.

**Result: Tuned.** On the 140 tuning runs the residual detector caught 66 of 100 faults with 2 false alarms in 11.3 h.

Full report: [tuning.md](tuning.md). Made by `python scripts/m3_tune.py`.

| File | What it holds |
|---|---|
| [`tuning.md`](tuning.md) | The report: the thresholds and how each detector scores on the tuning runs. |
| [`calibration.json`](calibration.json) | The thresholds and model settings that GATE 3 and the replay page read. |
| [`tuning_summary.json`](tuning_summary.json) | Scores of the three detectors on the tuning runs. |

[All results](../README.md). Simulation only: the heat values are assumed, not measured.
