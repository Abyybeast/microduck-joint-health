"""The M3 run set: the tuning/test split, the simulation of one run, and its true temperatures."""

import math

import numpy as np
import pytest

from joint_health import dataset, faults, motor, thermal

# ---------------------------------------------------------------- the split


@pytest.fixture(scope="module")
def split():
    return dataset.make_split()


def test_split_is_the_same_every_time(split):
    assert [s.to_dict() for s in dataset.make_split()] == [s.to_dict() for s in split]


def test_split_sizes(split):
    tuning = [s for s in split if s.split == "tuning"]
    test = [s for s in split if s.split == "test"]
    assert len(tuning) == 140 and len(test) == 190
    for runs, per_kind in ((tuning, 20), (test, 30)):
        assert sum(s.fault is None for s in runs) == 40
        for kind in faults.KINDS:
            of_kind = [s for s in runs if s.fault and s.fault.kind == kind]
            assert len(of_kind) == per_kind
            for scenario in dataset.SCENARIOS:
                assert sum(s.scenario == scenario for s in of_kind) == per_kind // 5
        for scenario in dataset.SCENARIOS:
            assert sum(s.fault is None and s.scenario == scenario for s in runs) == 8


def test_whole_runs_never_share_a_seed_or_an_id(split):
    assert len({s.seed for s in split}) == len(split)
    assert len({s.run_id for s in split}) == len(split)
    assert all(1000 <= s.seed < 2000 for s in split if s.split == "tuning")
    assert all(2000 <= s.seed < 3000 for s in split if s.split == "test")


def test_test_severities_are_never_used_for_tuning(split):
    for kind in faults.KINDS:
        tuning = {s.fault.severity for s in split if s.split == "tuning" and s.fault and s.fault.kind == kind}
        test = {s.fault.severity for s in split if s.split == "test" and s.fault and s.fault.kind == kind}
        assert tuning and test and not tuning & test
        assert tuning == set(dataset.TUNING.severities[kind])
        assert test == set(dataset.TEST.severities[kind])


def test_every_fault_is_inside_the_plan_and_on_a_leg(split):
    for spec in split:
        if spec.fault is None:
            continue
        assert spec.fault.onset_s == int(spec.fault.onset_s)
        assert dataset.ONSET_RANGE_S[0] <= spec.fault.onset_s <= dataset.ONSET_RANGE_S[1]
        if spec.fault.kind == "overload":
            assert spec.fault.joint is None
        else:
            assert spec.fault.joint in faults.LEG_JOINTS


def test_fault_joints_cover_all_ten_leg_servos(split):
    for kind in ("friction", "jam", "backlash", "poor_cooling"):
        joints = {s.fault.joint for s in split if s.fault and s.fault.kind == kind and s.split == "test"}
        assert joints == set(faults.LEG_JOINTS)


def test_units_draws_are_in_their_ranges(split):
    low, high = dataset.UNIT_SPREAD
    for spec in split:
        assert dataset.AMBIENT_RANGE_C[0] <= spec.ambient_c <= dataset.AMBIENT_RANGE_C[1]
        for draws in (spec.friction_unit, spec.capacity_unit, spec.resistance_unit):
            assert len(draws) == len(dataset.SERVO_JOINTS)
            assert all(low <= v <= high for v in draws)
        assert spec.duration_s == dataset.DURATION_S


def test_split_round_trips_through_json(tmp_path, split):
    path = dataset.save_split(tmp_path / "split.json", split)
    assert [s.to_dict() for s in dataset.load_split(path)] == [s.to_dict() for s in split]


def test_save_split_refuses_to_overwrite(tmp_path, split):
    path = dataset.save_split(tmp_path / "split.json", split[:3])
    with pytest.raises(FileExistsError):
        dataset.save_split(path, split[:3])


def test_true_thermal_params_scale_the_nominal_node(split):
    spec = split[0]
    params = dataset.true_thermal_params(spec)
    nominal = thermal.ThermalParams()
    assert len(params) == len(dataset.SERVO_JOINTS)
    for p, c, r in zip(params, spec.capacity_unit, spec.resistance_unit):
        assert p.capacity_j_per_k == pytest.approx(nominal.capacity_j_per_k * c)
        assert p.resistance_k_per_w == pytest.approx(nominal.resistance_k_per_w * r)
        assert p.ambient_c == spec.ambient_c


def _spec(fault=None, scenario="squat", duration=4.0, seed=7, units=1.0):
    n = len(dataset.SERVO_JOINTS)
    return dataset.RunSpec(
        run_id="t", split="tuning", scenario=scenario, seed=seed, fault=fault, duration_s=duration,
        ambient_c=25.0, friction_unit=(units,) * n, capacity_unit=(1.0,) * n, resistance_unit=(1.0,) * n,
    )


def test_true_temperatures_of_a_healthy_unit_follow_the_nominal_node():
    heat = np.tile(np.linspace(0.1, 1.5, len(dataset.SERVO_JOINTS)), (600, 1))
    temps = dataset.true_temperatures(_spec(duration=600.0), heat)
    expected = thermal.simulate(heat, 1.0, thermal.ThermalParams(ambient_c=25.0))
    np.testing.assert_allclose(temps, expected)


def test_poor_cooling_raises_only_its_servo_and_only_after_onset():
    heat = np.full((600, len(dataset.SERVO_JOINTS)), 1.0)
    knee = dataset.SERVO_JOINTS.index("left_knee")
    healthy = dataset.true_temperatures(_spec(duration=600.0), heat)
    poor = dataset.true_temperatures(
        _spec(faults.Fault("poor_cooling", "left_knee", 2.0, 200.0), duration=600.0), heat)
    np.testing.assert_array_equal(poor[:201], healthy[:201])
    others = [i for i in range(len(dataset.SERVO_JOINTS)) if i != knee]
    np.testing.assert_array_equal(poor[:, others], healthy[:, others])
    assert poor[-1, knee] > healthy[-1, knee] + 5.0
    # from onset on the servo relaxes towards ambient + heat * 2 R_th
    params = thermal.ThermalParams(ambient_c=25.0).scaled(resistance=2.0)
    np.testing.assert_allclose(poor[201:, knee],
                               thermal.simulate(heat[200:, knee], 1.0, params, start_c=healthy[200, knee])[1:])


def test_fall_time_is_the_first_sample_past_the_tilt_limit():
    t = np.arange(6) * 0.02
    up_z = np.cos(np.radians([0, 10, 59, 61, 80, 20]))
    assert dataset.fall_time(t, up_z) == pytest.approx(0.06)
    assert dataset.fall_time(t, np.ones(6)) is None


def test_supply_current_uses_the_sagged_voltage_of_the_step_before():
    torque = np.array([[0.2, -0.1], [0.3, 0.0], [0.0, 0.0]])
    dq = np.array([[1.0, 0.0], [-2.0, 0.5], [0.0, 0.0]])
    kt, resistance = np.array([0.35, 0.37]), np.array([2.5, 2.8])
    current, vin = dataset.supply_current(torque, dq, kt, resistance, vin=7.4, drop_gain=0.1, vin_min=6.0)
    np.testing.assert_allclose(vin, [7.4, 7.4 - 0.1 * 0.3, 7.4 - 0.1 * 0.3])
    phase = torque / kt
    volts = motor.terminal_voltage(phase, resistance, kt, dq)
    np.testing.assert_allclose(current, volts * phase / vin[:, None])


def test_supply_voltage_never_sags_below_the_floor():
    torque = np.full((2, 3), 50.0)
    _, vin = dataset.supply_current(torque, np.zeros((2, 3)), np.ones(3), np.ones(3),
                                    vin=7.4, drop_gain=0.1, vin_min=6.0)
    assert vin[1] == 6.0


# ---------------------------------------------------------------- in the simulator

sim = pytest.mark.sim


@pytest.fixture(scope="module")
def sr():
    pytest.importorskip("mujoco")
    pytest.importorskip("bam")
    from joint_health import sim_runner

    try:
        sim_runner.upstream_dir()
    except FileNotFoundError as error:
        pytest.skip(str(error))
    return sim_runner


@sim
def test_servo_joints_are_the_model_joints(sr):
    session = sr.Session(sr.Scenario(name="x", duration_s=0.1, squat=True))
    assert session.joint_names == dataset.SERVO_JOINTS


@sim
def test_a_recording_is_the_run_seen_at_50_hz(sr):
    spec = _spec(duration=4.0, units=1.1)
    rec = dataset.simulate(spec)
    run = sr.run(sr.Scenario(name="squat", duration_s=4.0, squat=True, command_delay=True, seed=7,
                             friction_scale={name: 1.1 for name in dataset.SERVO_JOINTS}))
    assert rec.t.shape == (200,) and rec.q.shape == (200, 15)
    np.testing.assert_allclose(rec.t, run.t[::4], atol=1e-6)
    np.testing.assert_allclose(rec.q, run.q[::4], atol=1e-6)
    np.testing.assert_allclose(rec.dq, run.dq[::4], atol=1e-5)
    np.testing.assert_allclose(rec.q_target, run.q_target[::4], atol=1e-6)
    current, vin = dataset.supply_current(run.torque, run.dq, run.kt, run.resistance,
                                          vin=7.4, drop_gain=0.1, vin_min=6.0)
    np.testing.assert_allclose(rec.supply_a, current[::4], atol=1e-6)
    np.testing.assert_allclose(rec.vin, vin[::4], atol=1e-6)
    heat = (run.copper_w + run.friction_w).reshape(4, 200, 15).mean(axis=1)
    np.testing.assert_allclose(rec.heat_w, heat, rtol=1e-5, atol=1e-7)
    assert rec.fell_at_s is None


@sim
def test_a_fault_run_is_the_healthy_run_until_onset(sr):
    healthy = dataset.simulate(_spec(duration=4.0))
    faulty = dataset.simulate(_spec(faults.Fault("friction", "left_knee", 5.0, 2.0), duration=4.0))
    before = healthy.t < 2.0
    np.testing.assert_array_equal(faulty.q[before], healthy.q[before])
    np.testing.assert_array_equal(faulty.heat_w[:2], healthy.heat_w[:2])
    knee = dataset.SERVO_JOINTS.index("left_knee")
    assert not np.allclose(faulty.q[~before, knee], healthy.q[~before, knee])


@sim
def test_recording_round_trips_through_npz(tmp_path, sr):
    rec = dataset.simulate(_spec(faults.Fault("jam", "right_knee", 1.0, 1.0), duration=2.0))
    loaded = dataset.Recording.load(rec.save(tmp_path / "run.npz"))
    assert loaded.spec.to_dict() == rec.spec.to_dict()
    for name in ("t", "q", "dq", "q_target", "supply_a", "vin", "heat_w", "trunk_up_z"):
        np.testing.assert_array_equal(getattr(loaded, name), getattr(rec, name))
    assert loaded.fell_at_s == rec.fell_at_s
