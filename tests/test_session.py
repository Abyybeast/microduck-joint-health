"""The stepping session that the batch runner and the live server share.

The golden digests (``joint_health.golden``) were recorded from ``sim_runner.run``
before the loop moved into :class:`sim_runner.Session`. A run must stay bit for bit the
same, or the GATE 0 and GATE 1 numbers in the README no longer come from the code here.
"""

import sys

import numpy as np
import pytest

from joint_health import golden, policies
from joint_health import sim_runner as sr

pytestmark = pytest.mark.sim

mujoco = pytest.importorskip("mujoco")
pytest.importorskip("bam")
pytest.importorskip("onnxruntime")
try:
    sr.upstream_dir()
except FileNotFoundError as error:
    pytest.skip(str(error), allow_module_level=True)

POLICY = policies.policy_path("velstand.onnx")
HAVE_POLICY = POLICY.is_file() and policies.sha256(POLICY) == policies.PINNED_SHA256["velstand.onnx"]
needs_policy = pytest.mark.skipif(not HAVE_POLICY, reason="velstand.onnx v11 is not in the cache")


GOLDEN = golden.cases()
# Digests hold for the platform and MuJoCo build they were recorded on; elsewhere the
# last bits of a float may differ, and CI compares the GATE results instead.
same_build = pytest.mark.skipif(
    (sys.platform, mujoco.__version__) != golden.RECORDED_ON,
    reason=f"golden digests were recorded on {golden.RECORDED_ON}",
)


@same_build
@pytest.mark.parametrize("key", sorted(GOLDEN))
def test_run_is_bit_for_bit_the_recorded_run(key):
    scenario, _, expected = GOLDEN[key]
    if scenario.policy and not HAVE_POLICY:
        pytest.skip("velstand.onnx v11 is not in the cache")
    assert golden.digest(sr.run(scenario)) == expected


WORN = sr.Scenario(name="worn", duration_s=1.0, squat=True,
                   friction_scale={"left_knee": 5.0}, trunk_extra_mass_kg=0.2)
SQUAT = sr.Scenario(name="squat", duration_s=1.0, squat=True)
STEPS = 200  # 1 s at 5 ms


def _steps(session, count):
    return [session.step() for _ in range(count)]


def _column(records, key):
    return np.array([r[key] for r in records])


def test_session_steps_reproduce_the_batch_run():
    batch = sr.run(WORN)
    session = sr.Session(WORN)
    records = _steps(session, len(batch.t))
    for key in ("t", "q", "dq", "q_target", "torque", "copper_w", "friction_w", "trunk_pos",
                "trunk_quat", "ground_force_z", "foot_force_z", "gantry_force"):
        assert np.array_equal(_column(records, key), getattr(batch, key)), key
    assert session.t == pytest.approx(WORN.duration_s)


def test_session_names_the_joints_and_the_total_mass_like_the_batch_run():
    batch = sr.run(SQUAT)
    session = sr.Session(SQUAT)
    assert session.joint_names == batch.joint_names
    assert session.total_mass_kg == pytest.approx(batch.total_mass_kg)


def test_friction_scale_is_set_from_the_fit_and_never_compounds():
    session = sr.Session(SQUAT)
    knee = session.joint_names.index("left_knee")
    fit = session.friction_params()["friction_base"][knee]
    session.set_friction_scale("left_knee", 3.0)
    session.set_friction_scale("left_knee", 3.0)
    assert session.friction_params()["friction_base"][knee] == pytest.approx(3.0 * fit)
    session.set_friction_scale("left_knee", 1.0)
    assert session.friction_params()["friction_base"][knee] == pytest.approx(fit)


def test_friction_scale_from_the_scenario_is_the_starting_scale():
    session = sr.Session(WORN)
    assert session.friction_scale["left_knee"] == 5.0
    assert session.friction_scale["right_knee"] == 1.0


def test_unknown_joint_is_refused():
    session = sr.Session(SQUAT)
    with pytest.raises(ValueError, match="unknown joint"):
        session.set_friction_scale("left_wing", 2.0)


def test_friction_raised_mid_run_stalls_that_knee_from_then_on():
    # Five times the friction stalls the knee, as in GATE 0. A stalled knee
    # dissipates less friction heat, not more, so the test reads its travel.
    healthy, worn = sr.Session(SQUAT), sr.Session(SQUAT)
    before_h, before_w = _steps(healthy, STEPS // 2), _steps(worn, STEPS // 2)
    worn.set_friction_scale("left_knee", 5.0)
    after_h, after_w = _steps(healthy, STEPS // 2), _steps(worn, STEPS // 2)
    knee = healthy.joint_names.index("left_knee")
    assert np.array_equal(_column(before_h, "torque"), _column(before_w, "torque"))
    travel_h = np.ptp(_column(after_h, "q")[:, knee])
    travel_w = np.ptp(_column(after_w, "q")[:, knee])
    assert travel_w < travel_h / 3


def test_extra_mass_mid_run_changes_the_total_mass_and_can_be_taken_off():
    session = sr.Session(SQUAT)
    base = session.total_mass_kg
    session.set_extra_mass(0.2)
    assert session.total_mass_kg == pytest.approx(base + 0.2)
    assert session.extra_mass_kg == pytest.approx(0.2)
    session.set_extra_mass(0.0)
    assert session.total_mass_kg == pytest.approx(base)


def test_extra_mass_mid_run_loads_the_knees_more():
    light, heavy = sr.Session(SQUAT), sr.Session(SQUAT)
    _steps(light, 40), _steps(heavy, 40)
    heavy.set_extra_mass(0.3)
    knees = [light.joint_names.index(n) for n in ("left_knee", "right_knee")]
    light_torque = np.abs(_column(_steps(light, 160), "torque")[:, knees]).mean()
    heavy_torque = np.abs(_column(_steps(heavy, 160), "torque")[:, knees]).mean()
    assert heavy_torque > 1.1 * light_torque


def test_command_needs_a_policy():
    session = sr.Session(SQUAT)
    with pytest.raises(ValueError, match="policy"):
        session.set_command(0.1, 0.0, 0.0)


@needs_policy
def test_command_set_mid_run_steers_the_policy():
    still = sr.Scenario(name="stand", duration_s=6.0, policy=str(POLICY), command_delay=True)
    standing, walking = sr.Session(still), sr.Session(still)
    _steps(standing, 200), _steps(walking, 200)
    walking.set_command(0.3, 0.0, 0.0)
    assert walking.command == (0.3, 0.0, 0.0)
    _steps(standing, 800), _steps(walking, 800)
    moved = walking.data.qpos[:2] - standing.data.qpos[:2]
    assert np.linalg.norm(moved) > 0.2
