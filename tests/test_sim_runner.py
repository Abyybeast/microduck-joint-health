"""Headless runner on the real upstream model (MuJoCo + BAM + pinned clone)."""

import dataclasses

import numpy as np
import pytest

from joint_health import motor
from joint_health import sim_runner as sr

pytestmark = pytest.mark.sim

pytest.importorskip("mujoco")
pytest.importorskip("bam")
try:
    sr.upstream_dir()
except FileNotFoundError as error:  # the pinned clone is not on this machine
    pytest.skip(str(error), allow_module_level=True)

JOINTS = (
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
)
LEFT_KNEE = JOINTS.index("left_knee")
RIGHT_KNEE = JOINTS.index("right_knee")
LEFT_ANKLE = JOINTS.index("left_ankle")
GRAVITY = 9.81


@pytest.fixture(scope="module")
def standing():
    return sr.run(sr.Scenario(name="standing", duration_s=3.0))


@pytest.fixture(scope="module")
def squat():
    return sr.run(sr.Scenario(name="squat", duration_s=4.0, squat=True))


@pytest.fixture(scope="module")
def loaded_squat():
    return sr.run(
        sr.Scenario(name="loaded_squat", duration_s=10.0, squat=True, trunk_extra_mass_kg=0.2)
    )


def test_joints_come_in_the_protocol_order(standing):
    assert tuple(standing.joint_names) == JOINTS


def test_standing_targets_are_the_upstream_home_pose(standing):
    # HOME_POSE in microduck_rl/src/mjlab_microduck/sim/body_server.py @ 5cb94ac
    home_pose = (
        0.0, -0.0873, -0.4579, -0.0049, 0.4530,
        0.3491, 0.3491, 0.0, 0.0, 0.0,
        0.0, 0.0873, 0.4579, 0.0049, -0.4530,
    )

    np.testing.assert_allclose(standing.q_target[0], home_pose, atol=1e-6)
    np.testing.assert_allclose(standing.q_target[-1], home_pose, atol=1e-6)


def test_saved_run_loads_back_identical(tmp_path, squat):
    path = squat.save(tmp_path / "squat.npz")

    loaded = sr.RunResult.load(path)

    assert loaded.scenario == squat.scenario
    assert tuple(loaded.joint_names) == tuple(squat.joint_names)
    assert loaded.meta == squat.meta
    arrays = [f.name for f in dataclasses.fields(squat)
              if isinstance(getattr(squat, f.name), np.ndarray)]
    assert "foot_force_z" in arrays and len(arrays) >= 15
    for name in arrays:
        np.testing.assert_array_equal(getattr(loaded, name), getattr(squat, name), err_msg=name)


def test_save_returns_the_file_it_wrote_when_the_name_has_no_extension(tmp_path, squat):
    path = squat.save(tmp_path / "squat")

    assert path.name == "squat.npz"
    assert sr.RunResult.load(path).scenario == squat.scenario


def test_time_stamps_are_exact_multiples_of_the_step(standing):
    # so that the sample at 2 s belongs to a window that starts at 2 s
    np.testing.assert_array_equal(standing.t, np.arange(600) * 0.005)


def test_every_signal_has_one_row_per_step_and_one_column_per_joint(standing):
    steps = round(3.0 / 0.005)

    assert standing.t.shape == (steps,)
    for signal in (standing.q, standing.dq, standing.q_target, standing.torque,
                   standing.copper_w, standing.friction_w):
        assert signal.shape == (steps, 15)


def test_metal_gear_knee_and_plastic_gear_ankle_use_their_bam_constants(standing):
    assert standing.kt[LEFT_KNEE] == pytest.approx(0.353, abs=1e-3)
    assert standing.resistance[LEFT_KNEE] == pytest.approx(2.524, abs=1e-3)
    assert standing.kt[LEFT_ANKLE] == pytest.approx(0.366, abs=1e-3)
    assert standing.resistance[LEFT_ANKLE] == pytest.approx(2.811, abs=1e-3)


def test_meta_records_which_joints_have_metal_gears(standing):
    assert standing.meta["servo_overrides"] == [
        [r"(left|right)_hip_pitch|(left|right)_knee|neck_pitch", "xl330m288t-MG"]]


def test_duck_stays_upright_on_the_gantry_while_standing(standing):
    last_second = standing.t >= 2.0

    assert standing.trunk_up[last_second, 2].min() > 0.99
    assert standing.trunk_pos[last_second, 2].min() > 0.09


def test_ground_carries_the_whole_weight_because_the_gantry_carries_none(standing):
    last_second = standing.t >= 2.0
    weight = standing.total_mass_kg * GRAVITY

    assert standing.ground_force_z[last_second].mean() == pytest.approx(weight, rel=0.02)
    assert np.all(standing.gantry_force[:, 2] == 0.0)


def test_feet_carry_the_whole_weight_while_standing(standing):
    last_second = standing.t >= 2.0

    assert standing.foot_force_z.shape == (600, 2)  # left, right
    assert standing.foot_force_z[last_second].min() > 1.0  # N on each foot
    np.testing.assert_allclose(
        standing.foot_force_z.sum(axis=1), standing.ground_force_z, atol=1e-9
    )
    assert sr.off_foot_share(standing, 2.0, 3.0) == pytest.approx(0.0, abs=1e-9)


def test_loaded_squat_ends_with_part_of_the_weight_on_the_shanks(squat, loaded_squat):
    # +200 g: the duck sinks until the shanks rest on the floor (seen from about 7 s)
    assert sr.off_foot_share(squat, 2.0, 4.0) == pytest.approx(0.0, abs=1e-9)
    assert sr.off_foot_share(loaded_squat, 8.0, 10.0) > 0.02


def test_copper_heat_is_i_squared_r_of_the_recorded_motor_torque(squat):
    current = motor.phase_current(squat.torque, squat.kt)

    np.testing.assert_allclose(
        squat.copper_w, motor.copper_loss(current, squat.resistance), rtol=1e-12
    )


def test_squat_command_reaches_the_knees(squat):
    assert np.ptp(squat.q_target[:, LEFT_KNEE]) == pytest.approx(0.4, abs=1e-3)
    assert np.ptp(squat.q[:, LEFT_KNEE]) > 0.3
    assert np.ptp(squat.q[:, RIGHT_KNEE]) > 0.3


def test_joint_friction_takes_energy_out_and_never_puts_it_in(squat):
    mean_friction = squat.friction_w.mean(axis=0)

    assert np.all(mean_friction >= 0.0)
    assert mean_friction[LEFT_KNEE] > 0.0


def test_squat_heats_the_knees_more_than_standing(standing, squat):
    standing_heat = sr.mean_heat(standing, 2.0, 3.0)
    squat_heat = sr.mean_heat(squat, 2.0, 4.0)

    assert squat_heat["left_knee"]["copper_w"] > standing_heat["left_knee"]["copper_w"]
    assert squat_heat["right_knee"]["copper_w"] > standing_heat["right_knee"]["copper_w"]


def test_mean_heat_total_is_copper_plus_friction(squat):
    knee = sr.mean_heat(squat, 2.0, 4.0)["left_knee"]

    assert knee["total_w"] == pytest.approx(knee["copper_w"] + knee["friction_w"])


def test_the_same_scenario_gives_the_same_run():
    first = sr.run(sr.Scenario(name="squat", duration_s=1.0, squat=True))
    second = sr.run(sr.Scenario(name="squat", duration_s=1.0, squat=True))

    np.testing.assert_array_equal(first.torque, second.torque)


def test_extra_trunk_mass_adds_to_the_total_mass(standing):
    loaded = sr.run(sr.Scenario(name="loaded", duration_s=0.05, trunk_extra_mass_kg=0.2))

    assert loaded.total_mass_kg == pytest.approx(standing.total_mass_kg + 0.2)


def test_friction_scale_multiplies_the_friction_terms_of_the_named_joint_only(standing):
    worn = sr.run(sr.Scenario(name="worn", duration_s=0.05, friction_scale={"left_knee": 2.0}))

    for term in ("friction_base", "friction_viscous", "load_friction_motor"):
        healthy, scaled = standing.friction_params[term], worn.friction_params[term]
        assert scaled[LEFT_KNEE] == pytest.approx(2.0 * healthy[LEFT_KNEE])
        assert scaled[RIGHT_KNEE] == pytest.approx(healthy[RIGHT_KNEE])


def test_friction_scale_leaves_the_stribeck_shape_alone(standing):
    worn = sr.run(sr.Scenario(name="worn", duration_s=0.05, friction_scale={"left_knee": 2.0}))

    assert "dtheta_stribeck" not in worn.friction_params
    assert worn.motor_params["dtheta_stribeck"][LEFT_KNEE] == pytest.approx(
        standing.motor_params["dtheta_stribeck"][LEFT_KNEE]
    )


def test_friction_scale_rejects_an_unknown_joint():
    with pytest.raises(ValueError, match="left_elbow"):
        sr.run(sr.Scenario(name="bad", duration_s=0.05, friction_scale={"left_elbow": 2.0}))
