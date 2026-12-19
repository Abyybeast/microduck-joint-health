"""Write the README.md guides of results/, so that each folder reads well on GitHub.

Usage:
    python scripts/results_index.py           # results/README.md and one README.md per results folder
    python scripts/results_index.py --check   # exit 1 when a guide is out of date

GitHub shows a folder's README.md under its file list, so each guide says what the folder answers,
the result, the plot, and what every file in it holds. Each result line is read from the folder's
summary JSON; nothing is typed in by hand. A file in results/ that has no description below stops
the script, so a new output cannot appear without an explanation.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parents[1]
GUIDE = "README.md"


def _gate3_line(s: dict) -> tuple[str, str]:
    c, res = s["criterion"], s["summary"]["residual"]
    detail = (f"the model-based (residual) detector caught {c['residual_detected']} of {res['faults']} faults, "
              f"the plain 60 °C alarm {c['baseline_detected']}; but the residual detector raised "
              f"{res['false_alarms']} false alarms in {res['exposure_h']:.1f} h "
              f"({c['residual_false_alarms_per_hour']:.2f} per hour, limit {c['limit_per_hour']:g})")
    return ("Passed" if c["residual_beats_baseline"] else "Failed"), detail


def _noise_line(s: dict) -> tuple[str, str]:
    c, res = s["criterion"], s["summary"]["residual"]
    detail = (f"with twice the sensor noise the residual detector caught {c['residual_detected']} of "
              f"{res['faults']} faults at {c['residual_false_alarms_per_hour']:.1f} false alarms per hour; "
              f"the 60 °C alarm still caught {c['baseline_detected']}")
    return ("Holds" if c["residual_beats_baseline"] else "Breaks down"), detail


def _tuning_line(s: dict) -> tuple[str, str]:
    r = s["residual"]
    detail = (f"on the {r['runs']} tuning runs the residual detector caught {r['detected']} of {r['faults']} "
              f"faults with {r['false_alarms']} false alarms in {r['exposure_h']:.1f} h")
    return "Tuned", detail


@dataclass(frozen=True)
class Folder:
    path: str                                   # relative to results/
    label: str
    title: str
    question: str
    made_by: str
    summary: str                                # the JSON the result line is read from
    result: Callable[[dict], tuple[str, str]]
    files: dict[str, str]                       # name -> what it holds; a subfolder ends in "/"
    report: str | None = None
    plot: str | None = None


FOLDERS = [
    Folder(
        "gate0", "GATE 0", "GATE 0: does the simulation match the plan's probe?",
        "Does this simulation reproduce the knee heat of the standing and squat probe in PLAN.md section 3?",
        "python scripts/gate0_reproduce.py", "summary.json",
        lambda s: ("Passed" if s["pass"] else "Failed", f"criterion: {s['criterion']}"),
        {
            "comparison.md": "The report: the six probe cases next to the plan's numbers.",
            "comparison.csv": "The same table as data: heat per knee, the plan's value and the difference, per case.",
            "summary.json": "Pass or fail, the criterion, software versions and the time-step check.",
            "bam_friction_ids.json": "Side check by `scripts/check_bam_friction_ids.py`: how BAM finds the "
                                     "joint friction force.",
        },
        report="comparison.md",
    ),
    Folder(
        "gate1", "GATE 1", "GATE 1: does the robot walk in the simulation?",
        "Does the upstream walking policy walk forward here, and does walking heat the legs more than standing?",
        "python scripts/gate1_walking.py", "summary.json",
        lambda s: ("Passed" if s["pass"] else "Failed",
                   "criteria: " + "; ".join(s["criteria"].values())),
        {
            "report.md": "The report: standing, walking, turning and the squat on several seeds.",
            "gate1.png": "Trunk paths and leg heat of every run.",
            "runs.csv": "One row per run: speed, travel, tilt, falls and heat per leg joint.",
            "summary.json": "Pass or fail per criterion and per seed, with the numbers behind them.",
        },
        report="report.md", plot="gate1.png",
    ),
    Folder(
        "gate2", "GATE 2", "GATE 2: does the heat model behave?",
        "Does one heat model per servo give sensible temperatures, and how far do they move when the "
        "assumed heat values change?",
        "python scripts/gate2_thermal.py", "summary.json",
        lambda s: ("Passed" if s["verdict"]["passed"] else "Failed",
                   "checks: " + ", ".join(k.removesuffix("_ok").replace("_", " ") + (" ok" if v else " FAILED")
                               for k, v in s["verdict"].items() if k.endswith("_ok"))),
        {
            "report.md": "The report: method, checks, and temperatures after 30 minutes and at steady state.",
            "gate2.png": "Temperature of each joint with the assumed heat values raised and lowered.",
            "joints.csv": "One row per scenario and joint: heat in, temperature after 30 minutes and at steady "
                          "state, with the low and high bounds.",
            "summary.json": "The verdict, the assumed parameters and their sources, and every check.",
        },
        report="report.md", plot="gate2.png",
    ),
    Folder(
        "m3", "M3 tuning", "M3: alarm thresholds, set on the tuning runs only",
        "Where should each detector's alarm thresholds sit? Set on the tuning runs, never on the test runs.",
        "python scripts/m3_tune.py", "tuning_summary.json", _tuning_line,
        {
            "tuning.md": "The report: the thresholds and how each detector scores on the tuning runs.",
            "calibration.json": "The thresholds and model settings that GATE 3 and the replay page read.",
            "tuning_summary.json": "Scores of the three detectors on the tuning runs.",
        },
        report="tuning.md",
    ),
    Folder(
        "gate3", "GATE 3", "GATE 3: the three detectors on test runs they never saw",
        "On the test runs, does the model-based detector catch more faults than a plain 60 °C alarm "
        "without too many false alarms?",
        "python scripts/gate3_evaluate.py", "summary.json", _gate3_line,
        {
            "report.md": "The report: the criterion, the result, and every test run.",
            "gate3.png": "Faults caught, false alarms and alarm delay for the three detectors.",
            "investigation.md": "Why the residual detector failed: where its false alarms come from "
                                "(`scripts/gate3_investigate.py`).",
            "investigation.json": "The numbers behind investigation.md.",
            "runs.csv": "One row per test run and detector: fault, onset, alarm time, delay, joint and kind found.",
            "alarms.csv": "Every alarm: detector, run, time, joint, label and the channel that raised it.",
            "ttl.csv": "Predicted against true time left before each faulty joint reaches its limit.",
            "summary.json": "The criterion, the result, and the scores of each detector.",
            "noise_x2/": "The same test with twice the sensor noise.",
        },
        report="report.md", plot="gate3.png",
    ),
    Folder(
        "gate3/noise_x2", "GATE 3, noise x2", "GATE 3 stress test: twice the sensor noise",
        "Does the GATE 3 result hold when the sensor noise is twice what was assumed?",
        "python scripts/gate3_evaluate.py --noise-scale 2", "summary.json",
        _noise_line,
        {
            "report.md": "The report, as in GATE 3.",
            "gate3.png": "Faults caught, false alarms and alarm delay with twice the noise.",
            "runs.csv": "One row per test run and detector.",
            "alarms.csv": "Every alarm.",
            "ttl.csv": "Predicted against true time left.",
            "summary.json": "The criterion, the result, and the scores of each detector.",
        },
        report="report.md", plot="gate3.png",
    ),
]


def _check_files(root: Path, folder: Folder) -> None:
    here = root / folder.path
    on_disk = {p.name + ("/" if p.is_dir() else "") for p in here.iterdir() if p.name != GUIDE}
    for name in sorted(on_disk - folder.files.keys()):
        raise ValueError(f"results/{folder.path}/{name} has no description in scripts/results_index.py")
    for name in sorted(folder.files.keys() - on_disk):
        raise ValueError(f"results/{folder.path}/{name} is described but missing")


def _result(root: Path, folder: Folder) -> tuple[str, str]:
    summary = json.loads((root / folder.path / folder.summary).read_text(encoding="utf-8"))
    return folder.result(summary)


def _folder_page(root: Path, folder: Folder) -> str:
    word, detail = _result(root, folder)
    up = "../" * (folder.path.count("/") + 1)
    lines = [f"# {folder.title}", "",
             f"**Question.** {folder.question}", "",
             f"**Result: {word}.** {detail[0].upper()}{detail[1:]}.", ""]
    if folder.report:
        lines += [f"Full report: [{folder.report}]({folder.report}). Made by `{folder.made_by}`.", ""]
    if folder.plot:
        lines += [f"![{folder.label}]({folder.plot})", ""]
    lines += ["| File | What it holds |", "|---|---|"]
    lines += [f"| [`{name}`]({name}) | {text} |" for name, text in folder.files.items()]
    lines += ["", f"[All results]({up}{GUIDE}). Simulation only: the heat values are assumed, not measured.", ""]
    return "\n".join(lines)


def _index_page(root: Path) -> str:
    lines = ["# Results", "",
             "Every file here is written by a script in [scripts/](../scripts/), and these guides by "
             "`scripts/results_index.py`. Simulation only: the heat values are assumed, not measured, and "
             "nothing has been compared with a real robot.", "",
             "| Step | Question | Result | Made by |", "|---|---|---|---|"]
    for folder in FOLDERS:
        word, detail = _result(root, folder)
        lines.append(f"| [{folder.label}]({folder.path}/) | {folder.question} | **{word}**: {detail} "
                     f"| `{folder.made_by.removeprefix('python ').split(' ')[0]}` |")
    lines += ["", "The tuning/test split itself is in [data/m3_split.json](../data/m3_split.json).", ""]
    return "\n".join(lines)


def build(root: Path) -> dict[Path, str]:
    """Every guide for the results folder ``root``: path -> text."""
    known = {f.path for f in FOLDERS}
    for d in sorted(p for p in root.rglob("*") if p.is_dir()):
        rel = d.relative_to(root).as_posix()
        if rel not in known:
            raise ValueError(f"results/{rel}/ has no description in scripts/results_index.py")
    pages = {root / GUIDE: _index_page(root)}
    for folder in FOLDERS:
        _check_files(root, folder)
        pages[root / folder.path / GUIDE] = _folder_page(root, folder)
    return pages


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, default=REPO / "results")
    ap.add_argument("--check", action="store_true", help="only report guides that are out of date")
    args = ap.parse_args(argv)
    stale = 0
    for path, text in build(args.results.resolve()).items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        stale += 1
        if args.check:
            print(f"out of date: {path}")
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path}")
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
