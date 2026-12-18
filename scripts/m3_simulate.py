"""Simulate every run of the M3 split into runs/m3/ (raw runs, not in Git).

Usage:  python scripts/m3_simulate.py [--workers N] [--split tuning|test] [--only RUN_ID ...]

Runs that already have a file are skipped, so an interrupted batch picks up where it
stopped. Tuning runs go first. Each run is regenerated from data/m3_split.json alone.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from joint_health import dataset, policies

REPO = Path(__file__).resolve().parents[1]
SPLIT = REPO / "data" / "m3_split.json"
RUNS = REPO / "runs" / "m3"


def _simulate(spec_dict: dict) -> tuple:
    spec = dataset.RunSpec.from_dict(spec_dict)
    start = time.perf_counter()
    rec = dataset.simulate(spec)
    path = RUNS / f"{spec.run_id}.npz"
    partial = path.with_name(path.stem + ".partial.npz")
    rec.save(partial)
    os.replace(partial, path)
    return spec.run_id, time.perf_counter() - start, rec.fell_at_s, path.stat().st_size


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--split", choices=("tuning", "test"))
    parser.add_argument("--only", nargs="*", metavar="RUN_ID")
    args = parser.parse_args(argv)

    if not policies.policy_path("velstand.onnx").is_file():
        print(policies.fetch("velstand.onnx"))
    specs = dataset.load_split(SPLIT)
    specs = [s for s in specs if (args.split is None or s.split == args.split)
             and (not args.only or s.run_id in args.only)]
    todo = [s for s in specs if not (RUNS / f"{s.run_id}.npz").exists()]
    print(f"{len(specs) - len(todo)} of {len(specs)} runs on disk; simulating {len(todo)} "
          f"with {args.workers} workers", flush=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    done = 0
    with ProcessPoolExecutor(args.workers, initializer=dataset.single_thread_onnx) as pool:
        futures = [pool.submit(_simulate, s.to_dict()) for s in todo]
        for future in as_completed(futures):
            run_id, seconds, fell, size = future.result()
            done += 1
            fell_text = "" if fell is None else f", fell at {fell:.1f} s"
            print(f"[{done}/{len(todo)}] {run_id}: {seconds:.0f} s, {size / 1e6:.1f} MB{fell_text}  "
                  f"(elapsed {(time.perf_counter() - started) / 60:.1f} min)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
