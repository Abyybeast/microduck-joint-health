# GATE 3: the three detectors on test runs they never saw

**Question.** On the test runs, does the model-based detector catch more faults than a plain 60 °C alarm without too many false alarms?

**Result: Failed.** The model-based (residual) detector caught 90 of 150 faults, the plain 60 °C alarm 11; but the residual detector raised 20 false alarms in 12.4 h (1.61 per hour, limit 0.5).

Full report: [report.md](report.md). Made by `python scripts/gate3_evaluate.py`.

![GATE 3](gate3.png)

| File | What it holds |
|---|---|
| [`report.md`](report.md) | The report: the criterion, the result, and every test run. |
| [`gate3.png`](gate3.png) | Faults caught, false alarms and alarm delay for the three detectors. |
| [`investigation.md`](investigation.md) | Why the residual detector failed: where its false alarms come from (`scripts/gate3_investigate.py`). |
| [`investigation.json`](investigation.json) | The numbers behind investigation.md. |
| [`runs.csv`](runs.csv) | One row per test run and detector: fault, onset, alarm time, delay, joint and kind found. |
| [`alarms.csv`](alarms.csv) | Every alarm: detector, run, time, joint, label and the channel that raised it. |
| [`ttl.csv`](ttl.csv) | Predicted against true time left before each faulty joint reaches its limit. |
| [`summary.json`](summary.json) | The criterion, the result, and the scores of each detector. |
| [`noise_x2/`](noise_x2/) | The same test with twice the sensor noise. |

[All results](../README.md). Simulation only: the heat values are assumed, not measured.
