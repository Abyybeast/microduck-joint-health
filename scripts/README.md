# Scripts

Each script does one step of [PLAN.md](../PLAN.md) and writes its output into the folder in the last
column. Run them from the repository root with `uv run --no-sync python scripts/<name>`; the order,
the options and the run times are in the main [README](../README.md#run).

| Step | Script | What it does | Writes |
|---|---|---|---|
| GATE 0 | [`gate0_reproduce.py`](gate0_reproduce.py) | Reproduces the standing and squat probe of PLAN.md section 3. | [`results/gate0/`](../results/gate0/) |
| GATE 0 | [`check_bam_friction_ids.py`](check_bam_friction_ids.py) | Side check: how BAM finds the joint friction force. | `results/gate0/bam_friction_ids.json` |
| GATE 1 | [`gate1_walking.py`](gate1_walking.py) | Records standing, walking, turning and the squat on several seeds. | [`results/gate1/`](../results/gate1/) |
| GATE 2 | [`gate2_thermal.py`](gate2_thermal.py) | Heats every servo for 60 minutes with the heat of the GATE 1 runs, with the heat capacity and thermal resistance at 0.7, 1.0 and 1.3 times their assumed values. | [`results/gate2/`](../results/gate2/) |
| M3 | [`m3_make_split.py`](m3_make_split.py) | Writes the tuning/test split once, before anything is tuned. | [`data/m3_split.json`](../data/m3_split.json) |
| M3 | [`m3_simulate.py`](m3_simulate.py) | Simulates every run of the split. | `runs/m3/` (raw runs, not in Git) |
| M3 | [`m3_tune.py`](m3_tune.py) | Sets the alarm thresholds on the tuning runs only. | [`results/m3/`](../results/m3/) |
| GATE 3 | [`gate3_evaluate.py`](gate3_evaluate.py) | Scores the three detectors on the test runs; `--noise-scale 2` repeats it with twice the sensor noise. | [`results/gate3/`](../results/gate3/) |
| GATE 3 | [`gate3_investigate.py`](gate3_investigate.py) | Finds where the residual detector's false alarms come from. | `results/gate3/investigation.*` |
| M4 | [`m4_export.py`](m4_export.py) | Exports test runs for the replay page. | [`site/data/`](../site/data/) |
| M5 | [`m5_capture.py`](m5_capture.py) | Captures frames of the live page, the replay page and the console. | `media/raw/` (not in Git) |
| M5 | [`m5_video.py`](m5_video.py) | Builds the explainer video and the README GIF from those frames. | `media/video/` (not in Git) |
| M5 | [`m5_social.py`](m5_social.py) | Builds the LinkedIn images from the results files. | `media/social/` (not in Git) |
| All | [`results_index.py`](results_index.py) | Writes the README guides in results/; `--check` reports a guide that is out of date. | [`results/`](../results/) |

The finished videos are in the [videos-v1 release](https://github.com/Abyybeast/microduck-joint-health/releases/tag/videos-v1).
The 3D explainer has its own source folder: [`video/cel_explainer/`](../video/cel_explainer/).
