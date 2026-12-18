"""What the robot sees: resolution, rate and noise of every signal, and nothing else."""

import dataclasses

import numpy as np
import pytest

from joint_health import dataset, sensors


def _recording(seconds=3, joints=len(dataset.SERVO_JOINTS), seed=5):
    n = seconds * 50
    rng = np.random.default_rng(0)
    spec = dataset.RunSpec(
        run_id="r", split="tuning", scenario="walk", seed=seed, fault=None, duration_s=float(seconds),
        ambient_c=24.3, friction_unit=(1.0,) * joints, capacity_unit=(1.0,) * joints,
        resistance_unit=(1.0,) * joints,
    )
    return dataset.Recording(
        spec=spec, joint_names=dataset.SERVO_JOINTS, t=np.arange(n) * 0.02,
        q=rng.uniform(-1, 1, (n, joints)).astype(np.float32),
        dq=rng.uniform(-3, 3, (n, joints)).astype(np.float32),
        q_target=rng.uniform(-1, 1, (n, joints)).astype(np.float32),
        supply_a=rng.uniform(-0.5, 1.0, (n, joints)).astype(np.float32),
        vin=np.linspace(7.4, 7.2, n).astype(np.float32),
        heat_w=np.full((seconds, joints), 0.5, dtype=np.float32),
        trunk_up_z=np.ones(n, dtype=np.float32), fell_at_s=None, meta={},
    )


@pytest.fixture
def rec():
    return _recording()


@pytest.fixture
def temps(rec):
    return dataset.true_temperatures(rec.spec, rec.heat_w) + 0.37


def test_the_robot_sees_only_bus_signals(rec, temps):
    obs = sensors.observe(rec, temps)
    fields = {f.name for f in dataclasses.fields(obs)}
    assert fields == {"run_id", "scenario", "joint_names", "t", "q", "dq", "q_target", "current_a",
                      "t_slow", "temp_c", "vin_v"}


def test_rates_are_the_daemon_rates(rec, temps):
    obs = sensors.observe(rec, temps)
    np.testing.assert_allclose(obs.t, rec.t)
    np.testing.assert_array_equal(obs.t_slow, [0.0, 1.0, 2.0, 3.0])
    assert obs.temp_c.shape == (4, 15) and obs.vin_v.shape == (4,)


def test_temperature_is_whole_degrees_rounded(rec, temps):
    obs = sensors.observe(rec, temps)
    np.testing.assert_array_equal(obs.temp_c, np.floor(temps + 0.5))


def test_voltage_is_tenths_of_a_volt_read_at_each_second(rec, temps):
    obs = sensors.observe(rec, temps)
    expected = np.round(rec.vin[[0, 49, 99, 149]] / 0.1) * 0.1
    np.testing.assert_allclose(obs.vin_v, expected, atol=1e-9)


def test_current_is_a_whole_milliamp_magnitude(rec, temps):
    obs = sensors.observe(rec, temps)
    assert (obs.current_a >= 0).all()
    np.testing.assert_allclose(obs.current_a * 1000, np.round(obs.current_a * 1000), atol=1e-9)
    model = sensors.SensorModel()
    error = np.abs(obs.current_a - np.abs(rec.supply_a))
    assert error.max() <= model.current_noise_a + model.current_lsb_a / 2 + 1e-9


def test_position_and_velocity_are_encoder_counts(rec, temps):
    model = sensors.SensorModel()
    obs = sensors.observe(rec, temps, model)
    counts = obs.q / model.position_lsb_rad
    np.testing.assert_allclose(counts, np.round(counts), atol=1e-6)
    assert np.abs(obs.q - rec.q).max() <= model.position_noise_rad + model.position_lsb_rad / 2 + 1e-6
    steps = obs.dq / model.velocity_lsb_radps
    np.testing.assert_allclose(steps, np.round(steps), atol=1e-6)
    assert np.abs(obs.dq - rec.dq).max() <= model.velocity_noise_radps + model.velocity_lsb_radps / 2 + 1e-5


def test_targets_are_exact(rec, temps):
    np.testing.assert_array_equal(sensors.observe(rec, temps).q_target, rec.q_target)


def test_noise_is_drawn_from_the_run_seed(rec, temps):
    a, b = sensors.observe(rec, temps), sensors.observe(rec, temps)
    np.testing.assert_array_equal(a.current_a, b.current_a)
    other = sensors.observe(_recording(seed=6), temps)
    assert not np.array_equal(a.current_a, other.current_a)


def test_without_noise_only_the_resolution_is_left(rec, temps):
    model = sensors.SensorModel(noise_scale=0.0)
    obs = sensors.observe(rec, temps, model)
    exact = np.abs(np.round(rec.supply_a.astype(float) / 0.001) * 0.001)
    np.testing.assert_allclose(obs.current_a, exact, atol=1e-9)


def test_every_number_has_a_source():
    model = sensors.SensorModel()
    for f in dataclasses.fields(model):
        if f.name != "noise_scale":
            assert f.name in sensors.SOURCES, f.name
    assert sensors.SOURCES["current_noise_a"].startswith("estimate:")
