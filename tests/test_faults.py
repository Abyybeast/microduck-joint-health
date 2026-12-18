"""Fault injection (PLAN.md section 5): what each fault changes, and when."""

import math

import numpy as np
import pytest

from joint_health import faults


def test_the_five_faults_of_the_plan():
    assert faults.KINDS == ("overload", "friction", "jam", "backlash", "poor_cooling")
    assert set(faults.SEVERITY_RANGE) == set(faults.KINDS) == set(faults.SEVERITY_UNIT)


def test_leg_joints_are_the_ten_leg_servos():
    assert len(faults.LEG_JOINTS) == 10
    assert all(name.startswith(("left_", "right_")) for name in faults.LEG_JOINTS)
    assert "left_knee" in faults.LEG_JOINTS and "right_ankle" in faults.LEG_JOINTS


@pytest.mark.parametrize("kind, severity", [
    ("overload", 49.0), ("overload", 301.0), ("friction", 1.4), ("friction", 5.1),
    ("jam", 0.2), ("jam", 5.1), ("backlash", 2.9), ("backlash", 12.1),
    ("poor_cooling", 1.4), ("poor_cooling", 2.1),
])
def test_severity_outside_the_plan_range_is_refused(kind, severity):
    joint = None if kind == "overload" else "left_knee"
    with pytest.raises(ValueError, match="severity"):
        faults.Fault(kind, joint, severity, onset_s=120.0)


def test_overload_has_no_joint_and_the_others_need_one():
    with pytest.raises(ValueError, match="joint"):
        faults.Fault("overload", "left_knee", 100.0, 120.0)
    with pytest.raises(ValueError, match="joint"):
        faults.Fault("friction", None, 2.0, 120.0)


def test_unknown_kind_and_negative_onset_are_refused():
    with pytest.raises(ValueError, match="kind"):
        faults.Fault("rust", "left_knee", 2.0, 120.0)
    with pytest.raises(ValueError, match="onset"):
        faults.Fault("friction", "left_knee", 2.0, -1.0)


def test_fault_round_trips_through_a_dict():
    fault = faults.Fault("backlash", "right_hip_roll", 8.0, 150.0)
    assert faults.Fault.from_dict(fault.to_dict()) == fault
    assert fault.to_dict() == {"kind": "backlash", "joint": "right_hip_roll", "severity": 8.0,
                               "onset_s": 150.0}


def test_poor_cooling_multiplies_only_its_own_thermal_resistance():
    names = ("left_knee", "right_knee", "neck_pitch")
    fault = faults.Fault("poor_cooling", "right_knee", 1.75, 200.0)
    np.testing.assert_array_equal(fault.resistance_factor(names), [1.0, 1.75, 1.0])
    for other in (faults.Fault("friction", "right_knee", 3.0, 200.0),
                  faults.Fault("overload", None, 100.0, 200.0)):
        np.testing.assert_array_equal(other.resistance_factor(names), [1.0, 1.0, 1.0])


def test_poor_cooling_changes_nothing_in_the_physics():
    assert not faults.Fault("poor_cooling", "left_knee", 1.5, 120.0).changes_physics
    for kind, severity in (("overload", 100.0), ("friction", 2.0), ("jam", 1.0), ("backlash", 6.0)):
        joint = None if kind == "overload" else "left_knee"
        assert faults.Fault(kind, joint, severity, 120.0).changes_physics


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


def _squat(sr, **kw):
    return sr.Session(sr.Scenario(name="squat", duration_s=4.0, squat=True, **kw))


@sim
def test_joint_stop_holds_the_joint_near_where_it_was(sr):
    session = _squat(sr)
    for _ in range(100):
        session.step()
    knee = session.joint_names.index("left_knee")
    centre = float(session.data.qpos[session.ctrl.qpos_indexes][knee])
    session.set_joint_stop("left_knee", centre, math.radians(1.0))
    angles = np.array([session.step()["q"][knee] for _ in range(400)])
    # the squat asks for 0.4 rad of knee travel per second; the stop allows 2 deg
    assert np.ptp(angles) < math.radians(2.0) + math.radians(0.5)
    assert abs(angles.mean() - centre) < math.radians(1.5)


@sim
def test_backlash_play_is_widened_on_the_passive_hinge_only(sr):
    session = _squat(sr)
    assert session.backlash_play("left_knee") == pytest.approx(math.radians(2.0))
    session.set_backlash("left_knee", math.radians(8.0))
    assert session.backlash_play("left_knee") == pytest.approx(math.radians(8.0))
    assert session.backlash_play("right_knee") == pytest.approx(math.radians(2.0))
    hinge = session.model.joint("passive_left_knee_backlash").id
    np.testing.assert_allclose(session.model.jnt_range[hinge], [-math.radians(4.0), math.radians(4.0)])


@sim
def test_apply_overload_adds_the_mass_in_grams(sr):
    session = _squat(sr)
    before = session.total_mass_kg
    faults.Fault("overload", None, 250.0, 0.0).apply(session)
    assert session.total_mass_kg == pytest.approx(before + 0.250)


@sim
def test_apply_friction_multiplies_the_unit_own_friction(sr):
    session = _squat(sr, friction_scale={"left_knee": 1.1})
    faults.Fault("friction", "left_knee", 3.0, 0.0).apply(session)
    assert session.friction_scale["left_knee"] == pytest.approx(3.3)
    assert session.friction_scale["right_knee"] == 1.0


@sim
def test_apply_jam_stops_the_joint_around_its_present_angle(sr):
    session = _squat(sr)
    for _ in range(60):
        session.step()
    knee = session.joint_names.index("right_knee")
    now = float(session.data.qpos[session.ctrl.qpos_indexes][knee])
    faults.Fault("jam", "right_knee", 2.0, 0.3).apply(session)
    joint = session.model.joint("right_knee").id
    np.testing.assert_allclose(session.model.jnt_range[joint],
                               [now - math.radians(2.0), now + math.radians(2.0)])


@sim
def test_apply_backlash_sets_the_total_play(sr):
    session = _squat(sr)
    faults.Fault("backlash", "left_ankle", 10.0, 0.0).apply(session)
    assert session.backlash_play("left_ankle") == pytest.approx(math.radians(10.0))


@sim
def test_apply_poor_cooling_leaves_the_model_alone(sr):
    session = _squat(sr)
    mass, ranges = session.total_mass_kg, session.model.jnt_range.copy()
    faults.Fault("poor_cooling", "left_knee", 2.0, 0.0).apply(session)
    assert session.total_mass_kg == mass
    np.testing.assert_array_equal(session.model.jnt_range, ranges)
    assert session.friction_scale["left_knee"] == 1.0
