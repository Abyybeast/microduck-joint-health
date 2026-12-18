"""Pure parts of the headless runner: squat command, gantry wrench, averaging.

The numbers are the probe definition in PLAN.md section 8 (M0):
gantry force ``-60*xy - 6*v_xy``, torque ``2.0*cross(up, z) - 0.05*omega``,
squat offset ``k = 0.1*(1 - cos(2*pi*t))`` with hip pitch ``-k``, knee ``+2k``,
ankle ``-k`` on the left and the mirror image on the right.
"""

import numpy as np
import pytest

from joint_health import sim_runner as sr

JOINTS = (
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
)


def offsets_by_name(t):
    return dict(zip(JOINTS, sr.squat_offsets(t, JOINTS)))


def test_squat_starts_from_the_home_pose():
    np.testing.assert_allclose(sr.squat_offsets(0.0, JOINTS), np.zeros(15), atol=1e-15)


def test_squat_bottom_bends_the_left_leg_by_k_2k_k():
    bottom = offsets_by_name(0.5)  # k = 0.2 rad at half a period

    assert bottom["left_hip_pitch"] == pytest.approx(-0.2)
    assert bottom["left_knee"] == pytest.approx(0.4)
    assert bottom["left_ankle"] == pytest.approx(-0.2)


def test_squat_right_leg_mirrors_the_left_leg():
    bottom = offsets_by_name(0.5)

    assert bottom["right_hip_pitch"] == pytest.approx(0.2)
    assert bottom["right_knee"] == pytest.approx(-0.4)
    assert bottom["right_ankle"] == pytest.approx(0.2)


def test_squat_leaves_every_other_joint_at_home():
    bottom = offsets_by_name(0.5)
    moving = {"hip_pitch", "knee", "ankle"}

    for name, value in bottom.items():
        if name.split("_", 1)[-1] not in moving:
            assert value == 0.0, name


def test_squat_repeats_every_second():
    np.testing.assert_allclose(
        sr.squat_offsets(0.3, JOINTS), sr.squat_offsets(7.3, JOINTS), atol=1e-12
    )


UPRIGHT = np.array([0.0, 0.0, 1.0])
ZERO2 = np.zeros(2)
ZERO3 = np.zeros(3)


def test_gantry_is_idle_when_the_trunk_is_upright_at_the_origin_and_at_rest():
    force, torque = sr.gantry_wrench(ZERO2, ZERO2, UPRIGHT, ZERO3)

    np.testing.assert_allclose(force, ZERO3, atol=1e-15)
    np.testing.assert_allclose(torque, ZERO3, atol=1e-15)


def test_gantry_pulls_the_trunk_back_to_the_origin_with_60_n_per_m():
    force, _ = sr.gantry_wrench(np.array([0.01, -0.02]), ZERO2, UPRIGHT, ZERO3)

    np.testing.assert_allclose(force, [-0.6, 1.2, 0.0])


def test_gantry_damps_horizontal_velocity_with_6_ns_per_m():
    force, _ = sr.gantry_wrench(ZERO2, np.array([0.0, 0.1]), UPRIGHT, ZERO3)

    np.testing.assert_allclose(force, [0.0, -0.6, 0.0])


def test_gantry_never_carries_weight():
    force, _ = sr.gantry_wrench(
        np.array([0.3, 0.3]), np.array([1.0, -1.0]), np.array([0.3, 0.1, 0.95]), np.ones(3)
    )

    assert force[2] == 0.0


def test_gantry_torque_turns_a_tilted_trunk_back_upright():
    angle = 0.1  # trunk rolled by +0.1 rad about the world x axis
    up = np.array([0.0, -np.sin(angle), np.cos(angle)])

    _, torque = sr.gantry_wrench(ZERO2, ZERO2, up, ZERO3)

    np.testing.assert_allclose(torque, [-2.0 * np.sin(angle), 0.0, 0.0], atol=1e-15)


def test_gantry_damps_angular_velocity():
    _, torque = sr.gantry_wrench(ZERO2, ZERO2, UPRIGHT, np.array([0.0, 0.0, 1.0]))

    np.testing.assert_allclose(torque, [0.0, 0.0, -0.05])


def test_window_mean_averages_only_the_samples_inside_the_window():
    t = np.arange(0.0, 4.0, 0.5)  # 0, 0.5, ..., 3.5
    values = np.column_stack([t, 10.0 * t])

    mean = sr.window_mean(t, values, 1.0, 3.0)  # samples at 1.0, 1.5, 2.0, 2.5

    np.testing.assert_allclose(mean, [1.75, 17.5])


def test_window_mean_refuses_an_empty_window():
    t = np.arange(0.0, 1.0, 0.1)

    with pytest.raises(ValueError, match="no samples"):
        sr.window_mean(t, t, 5.0, 6.0)


def _swing(t):
    return 0.1 * (1.0 - np.cos(2.0 * np.pi * t))  # 0.2 rad peak to peak at 1 Hz


def test_travel_per_cycle_gives_the_swing_of_each_full_cycle():
    t = np.arange(4000) * 0.005  # 20 s

    starts, travel = sr.travel_per_cycle(t, _swing(t), 1.0, 2.0, 20.0)

    np.testing.assert_allclose(starts, np.arange(2.0, 20.0))
    np.testing.assert_allclose(travel, 0.2, atol=1e-4)


def test_travel_per_cycle_does_not_count_slow_drift_as_swing():
    t = np.arange(4000) * 0.005
    stuck_and_sinking = np.where(t < 5.0, _swing(t), 0.0) + 0.02 * t  # swings 5 s, then only drifts

    _, travel = sr.travel_per_cycle(t, stuck_and_sinking, 1.0, 5.0, 20.0)

    np.testing.assert_allclose(travel, 0.02, atol=1e-3)  # the drift of one cycle
    assert np.ptp(stuck_and_sinking[t >= 5.0]) > 10 * travel.max()


def test_travel_per_cycle_leaves_out_a_cycle_that_does_not_fit_the_window():
    t = np.arange(1000) * 0.005  # 5 s

    starts, travel = sr.travel_per_cycle(t, _swing(t), 1.0, 2.0, 4.5)

    np.testing.assert_allclose(starts, [2.0, 3.0])
    assert travel.shape == (2,)


def test_stall_time_is_the_start_of_the_first_cycle_from_which_travel_stays_small():
    starts = np.arange(2.0, 10.0)
    travel = np.array([0.22, 0.20, 0.01, 0.18, 0.17, 0.008, 0.03, 0.002])  # one dip, then stalled

    assert sr.stall_time(starts, travel, 0.04) == 7.0


def test_stall_time_is_none_while_the_joint_still_swings_at_the_end():
    starts = np.arange(2.0, 6.0)

    assert sr.stall_time(starts, np.array([0.2, 0.01, 0.01, 0.2]), 0.04) is None
