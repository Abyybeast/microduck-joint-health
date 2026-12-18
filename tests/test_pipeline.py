"""From runs on disk to features, truth and leave-one-run-out calibrations."""

import numpy as np
import pytest

from joint_health import dataset, detectors, faults, pipeline, sensors, thermal

J = len(dataset.SERVO_JOINTS)
KNEE = dataset.SERVO_JOINTS.index("left_knee")


def spec(run_id="r", fault=None, scenario="walk", seconds=600, seed=3):
    return dataset.RunSpec(run_id=run_id, split="tuning", scenario=scenario, seed=seed, fault=fault,
                           duration_s=float(seconds), ambient_c=25.0, friction_unit=(1.0,) * J,
                           capacity_unit=(1.0,) * J, resistance_unit=(1.0,) * J)


def run_data(run_id="r", fault=None, fell=None, current=0.05, seconds=600, scenario="walk"):
    s = spec(run_id, fault, scenario, seconds)
    t = np.arange(1, seconds + 1, dtype=float)
    cur = np.full((seconds, J), current)
    heat = cur * 7.4
    temps = thermal.simulate(heat, 1.0, thermal.ThermalParams())
    f = detectors.Features(
        scenario=scenario, joint_names=dataset.SERVO_JOINTS, t=t, current_a=cur, heat_proxy_w=heat,
        track_rms_rad=np.full((seconds, J), 0.1), speed_rms_radps=np.full((seconds, J), 1.0),
        travel_rad=np.full((seconds, J), 0.3), temp_c=np.floor(temps[1:] + 0.5), vin_v=np.full(seconds, 7.4),
        temp0_c=np.full(J, 25.0))
    return pipeline.RunData(spec=s, features=f, true_temps=temps, heat_w=heat, fell_at_s=fell)


def test_the_healthy_stretch_ends_at_the_onset_or_the_fall():
    assert len(pipeline.healthy_stretch(run_data()).t) == 600
    jam = faults.Fault("jam", "left_knee", 2.0, 250.0)
    assert pipeline.healthy_stretch(run_data(fault=jam)).t[-1] == 250.0
    assert pipeline.healthy_stretch(run_data(fell=300.5)).t[-1] == 299.0
    assert pipeline.healthy_stretch(run_data(fell=90.0)) is None


def test_leave_one_out_fits_each_run_without_it():
    runs = [run_data(f"r{i}", current=c) for i, c in enumerate((0.04, 0.05, 0.06))]
    cals = pipeline.leave_one_out(runs, detectors.DEFAULT_KALMAN)
    assert set(cals) == {"r0", "r1", "r2"}
    mean = cals["r0"].baselines["walk"]["current_a"]["mean"][KNEE]
    assert mean == pytest.approx(0.055)
    everyone = pipeline.fit_all(runs, detectors.DEFAULT_KALMAN)
    assert everyone.baselines["walk"]["current_a"]["mean"][KNEE] == pytest.approx(0.05)


def test_leave_one_out_uses_the_healthy_stretch_of_fault_runs():
    jam = faults.Fault("jam", "left_knee", 2.0, 200.0)
    faulty = run_data("f", fault=jam, current=0.05)
    faulty.features.current_a[200:] = 1.0  # after the onset: must not enter the baseline
    runs = [run_data("a", current=0.05), run_data("b", current=0.05), faulty]
    mean = pipeline.leave_one_out(runs, detectors.DEFAULT_KALMAN)["a"].baselines["walk"]["current_a"]["mean"]
    assert mean[KNEE] == pytest.approx(0.05)


def _recording(seconds=4):
    n = seconds * 50
    rng = np.random.default_rng(0)
    s = spec(seconds=seconds)
    return dataset.Recording(
        spec=s, joint_names=dataset.SERVO_JOINTS, t=np.arange(n) * 0.02,
        q=rng.uniform(-1, 1, (n, J)).astype(np.float32), dq=rng.uniform(-3, 3, (n, J)).astype(np.float32),
        q_target=rng.uniform(-1, 1, (n, J)).astype(np.float32),
        supply_a=rng.uniform(-0.5, 1.0, (n, J)).astype(np.float32),
        vin=np.full(n, 7.4, dtype=np.float32), heat_w=np.full((seconds, J), 0.5, dtype=np.float32),
        trunk_up_z=np.ones(n, dtype=np.float32), fell_at_s=None, meta={})


def test_load_run_reads_the_bus_signals_and_caches_them(tmp_path):
    rec = _recording()
    rec.save(tmp_path / "runs" / "r.npz")
    run = pipeline.load_run(rec.spec, tmp_path / "runs", cache_dir=tmp_path / "cache")
    assert run.features.current_a.shape == (4, J)
    np.testing.assert_allclose(run.true_temps, dataset.true_temperatures(rec.spec, rec.heat_w))
    (tmp_path / "runs" / "r.npz").unlink()
    again = pipeline.load_run(rec.spec, tmp_path / "runs", cache_dir=tmp_path / "cache")
    np.testing.assert_array_equal(again.features.current_a, run.features.current_a)
    np.testing.assert_array_equal(again.features.temp0_c, run.features.temp0_c)
    assert again.fell_at_s is None


def test_the_cache_knows_the_sensor_model(tmp_path):
    rec = _recording()
    rec.save(tmp_path / "runs" / "r.npz")
    quiet = pipeline.load_run(rec.spec, tmp_path / "runs", sensors.SensorModel(noise_scale=0.0),
                              cache_dir=tmp_path / "cache")
    noisy = pipeline.load_run(rec.spec, tmp_path / "runs", sensors.SensorModel(noise_scale=2.0),
                              cache_dir=tmp_path / "cache")
    assert not np.array_equal(quiet.features.current_a, noisy.features.current_a)
