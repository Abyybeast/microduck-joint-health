"""From a simulated run on disk to what the detectors see and what the scoring knows.

The detectors get :class:`detectors.Features` (bus signals only). The truth (true
temperatures, true heat, the fall) stays with the scorer. Features are cached per run and
sensor model in ``runs/m3_features/`` (not in Git; rebuilt from ``runs/m3/``).
"""

from __future__ import annotations

import hashlib
import math
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import dataset, detectors, sensors

REPO = Path(__file__).resolve().parents[2]
RUNS_DIR = REPO / "runs" / "m3"
CACHE_DIR = REPO / "runs" / "m3_features"
FEATURES_VERSION = 1  # bump when window_features or observe change
MIN_STRETCH_S = detectors.FIT_FROM_S + 60.0  # shortest healthy stretch worth fitting on


@dataclass
class RunData:
    spec: dataset.RunSpec
    features: detectors.Features  # what the detectors see
    true_temps: np.ndarray  # [degC] at 0 s, 1 s, ... (scoring only)
    heat_w: np.ndarray  # [W] true heat of each second (scoring only)
    fell_at_s: float | None


def _cache_path(spec, model: sensors.SensorModel, cache_dir) -> Path:
    digest = hashlib.sha1(f"{FEATURES_VERSION}|{model!r}".encode()).hexdigest()[:10]
    return Path(cache_dir) / f"{spec.run_id}-{digest}.npz"


def load_run(spec, runs_dir=RUNS_DIR, model: sensors.SensorModel = sensors.SensorModel(),
             cache_dir=CACHE_DIR) -> RunData:
    """The run's features under sensor ``model`` and its truth, from the cache when there."""
    cached = _cache_path(spec, model, cache_dir)
    if cached.exists():
        with np.load(cached) as stored:
            f = detectors.Features(
                scenario=spec.scenario, joint_names=dataset.SERVO_JOINTS, temp0_c=stored["temp0_c"],
                **{name: stored[name] for name in detectors.Features.PER_WINDOW})
            fell = float(stored["fell_at_s"])
            return RunData(spec, f, stored["true_temps"], stored["heat_w"], None if math.isnan(fell) else fell)
    rec = dataset.Recording.load(Path(runs_dir) / f"{spec.run_id}.npz")
    if rec.spec.run_id != spec.run_id:
        raise ValueError(f"{spec.run_id}: the file holds {rec.spec.run_id}")
    temps = dataset.true_temperatures(spec, rec.heat_w)
    f = detectors.window_features(sensors.observe(rec, temps, model))
    run = RunData(spec, f, temps, np.asarray(rec.heat_w, dtype=float), rec.fell_at_s)
    cached.parent.mkdir(parents=True, exist_ok=True)
    partial = cached.with_name(cached.stem + ".partial.npz")
    np.savez_compressed(partial, temp0_c=f.temp0_c, true_temps=temps, heat_w=run.heat_w,
                        fell_at_s=np.nan if rec.fell_at_s is None else rec.fell_at_s,
                        **{name: getattr(f, name) for name in detectors.Features.PER_WINDOW})
    os.replace(partial, cached)
    return run


def _load(args):
    spec_dict, runs_dir, model, cache_dir = args
    return load_run(dataset.RunSpec.from_dict(spec_dict), runs_dir, model, cache_dir)


def load_runs(specs, runs_dir=RUNS_DIR, model: sensors.SensorModel = sensors.SensorModel(),
              cache_dir=CACHE_DIR, workers: int | None = None) -> list[RunData]:
    """:func:`load_run` for every spec, in order, on ``workers`` processes."""
    jobs = [(s.to_dict(), runs_dir, model, cache_dir) for s in specs]
    workers = workers or max(1, (os.cpu_count() or 2) - 2)
    if workers == 1:
        return [_load(job) for job in jobs]
    with ProcessPoolExecutor(workers) as pool:
        return list(pool.map(_load, jobs, chunksize=4))


def healthy_stretch(run: RunData) -> detectors.Features | None:
    """The windows in which the duck is up and still healthy (before the onset and the fall)."""
    end = math.inf
    if run.spec.fault is not None:
        end = float(run.spec.fault.onset_s)
    if run.fell_at_s is not None:
        end = min(end, math.floor(run.fell_at_s) - 1.0)
    f = run.features if math.isinf(end) else run.features.until(end)
    return f if len(f.t) >= MIN_STRETCH_S else None


def _by_scenario(runs):
    groups = {}
    for run in runs:
        groups.setdefault(run.spec.scenario, []).append(run)
    return groups


def fit_all(runs, kalman: dict) -> detectors.Calibration:
    """Healthy statistics of every scenario from the healthy stretches of ``runs``."""
    cal = detectors.Calibration.default()
    cal.kalman = dict(kalman)
    for scenario, group in _by_scenario(runs).items():
        stretches = [s for s in map(healthy_stretch, group) if s is not None]
        cal.set_scenario(scenario, detectors.fit_scenario(stretches, scenario, kalman))
    return cal


def leave_one_out(runs, kalman: dict) -> dict:
    """For each run, a calibration of its scenario fitted on every other run of that scenario."""
    out = {}
    for scenario, group in _by_scenario(runs).items():
        stretches = {run.spec.run_id: healthy_stretch(run) for run in group}
        for run in group:
            others = [s for run_id, s in stretches.items() if run_id != run.spec.run_id and s is not None]
            cal = detectors.Calibration.default()
            cal.kalman = dict(kalman)
            cal.set_scenario(scenario, detectors.fit_scenario(others, scenario, kalman))
            out[run.spec.run_id] = cal
    return out
