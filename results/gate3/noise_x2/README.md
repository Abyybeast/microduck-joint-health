# GATE 3 stress test: twice the sensor noise

**Question.** Does the GATE 3 result hold when the sensor noise is twice what was assumed?

**Result: Breaks down.** With twice the sensor noise the residual detector caught 1 of 150 faults at 15.2 false alarms per hour; the 60 °C alarm still caught 11.

Full report: [report.md](report.md). Made by `python scripts/gate3_evaluate.py --noise-scale 2`.

![GATE 3, noise x2](gate3.png)

| File | What it holds |
|---|---|
| [`report.md`](report.md) | The report, as in GATE 3. |
| [`gate3.png`](gate3.png) | Faults caught, false alarms and alarm delay with twice the noise. |
| [`runs.csv`](runs.csv) | One row per test run and detector. |
| [`alarms.csv`](alarms.csv) | Every alarm. |
| [`ttl.csv`](ttl.csv) | Predicted against true time left. |
| [`summary.json`](summary.json) | The criterion, the result, and the scores of each detector. |

[All results](../../README.md). Simulation only: the heat values are assumed, not measured.
