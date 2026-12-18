"""Gait measures on synthetic trunk motion with known answers."""

import numpy as np
import pytest

from joint_health import gait

DT = 0.005


def _yaw_quat(yaw):
    """MuJoCo quaternions (w, x, y, z) for rotations ``yaw`` about the vertical."""
    yaw = np.asarray(yaw, dtype=float)
    return np.stack([np.cos(yaw / 2), 0 * yaw, 0 * yaw, np.sin(yaw / 2)], axis=-1)


def _tilt_up(deg):
    """Trunk z axis tilted ``deg`` from vertical about the world x axis."""
    a = np.radians(np.asarray(deg, dtype=float))
    return np.stack([0 * a, -np.sin(a), np.cos(a)], axis=-1)


def test_yaw_of_a_rotation_about_the_vertical_is_its_angle():
    np.testing.assert_allclose(gait.yaw(_yaw_quat([0.0, 0.5, -1.2])), [0.0, 0.5, -1.2], atol=1e-12)


def test_yaw_is_unwrapped_past_half_a_turn():
    angles = np.linspace(0.0, 3 * np.pi, 400)

    np.testing.assert_allclose(gait.yaw(_yaw_quat(angles)), angles, atol=1e-9)


def test_yaw_rate_of_a_steady_turn():
    t = np.arange(2000) * DT
    quat = _yaw_quat(0.7 * t)

    assert gait.yaw_rate(t, quat, 2.0, 9.0) == pytest.approx(0.7, rel=1e-6)


def test_forward_speed_along_the_heading_is_the_speed():
    t = np.arange(2000) * DT
    heading = 0.4
    pos = np.stack([0.15 * t * np.cos(heading), 0.15 * t * np.sin(heading), 0.1 + 0 * t], axis=-1)

    assert gait.forward_speed(t, pos, _yaw_quat(heading + 0 * t), 1.0, 9.0) == pytest.approx(0.15, rel=1e-6)


def test_moving_sideways_is_not_forward_travel():
    t = np.arange(2000) * DT
    pos = np.stack([0 * t, 0.15 * t, 0.1 + 0 * t], axis=-1)  # facing +x, moving +y

    assert gait.forward_speed(t, pos, _yaw_quat(0 * t), 1.0, 9.0) == pytest.approx(0.0, abs=1e-12)


def test_walking_backward_is_negative_forward_speed():
    t = np.arange(2000) * DT
    pos = np.stack([-0.1 * t, 0 * t, 0.1 + 0 * t], axis=-1)

    assert gait.forward_speed(t, pos, _yaw_quat(0 * t), 1.0, 9.0) == pytest.approx(-0.1, rel=1e-6)


def test_forward_speed_follows_a_curved_path_while_net_travel_is_the_chord():
    # a quarter circle of radius 1 m walked at 0.2 m/s, always facing along the path
    t = np.arange(round(np.pi / 2 / 0.2 / DT) + 1) * DT
    angle = 0.2 * t
    pos = np.stack([np.sin(angle), 1 - np.cos(angle), 0.1 + 0 * t], axis=-1)
    quat = _yaw_quat(angle)

    assert gait.forward_speed(t, pos, quat, 0.0, t[-1]) == pytest.approx(0.2, rel=1e-3)
    chord = 2.0 * np.sin(angle[-1] / 2.0)  # about sqrt(2); the last sample is a little past 90 deg
    assert gait.net_travel(t, pos, 0.0, t[-1] + DT) == pytest.approx(chord, rel=1e-9)


def test_tilt_is_the_angle_of_the_trunk_axis_from_vertical():
    np.testing.assert_allclose(gait.tilt_deg(_tilt_up([0.0, 10.0, 75.0])), [0.0, 10.0, 75.0], atol=1e-9)


def test_a_duck_has_fallen_once_it_tilts_past_the_limit():
    assert not gait.fell(_tilt_up([0.0, 30.0, 59.0]))
    assert gait.fell(_tilt_up([0.0, 30.0, 61.0, 10.0]))


def test_leg_joints_are_the_ten_of_both_legs():
    names = ("left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
             "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
             "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle")

    legs = gait.leg_joints(names)

    assert [names[i] for i in legs] == [n for n in names if n.startswith(("left_", "right_"))]
    assert len(legs) == 10


def test_window_must_hold_samples():
    t = np.arange(100) * DT

    with pytest.raises(ValueError, match="no samples"):
        gait.yaw_rate(t, _yaw_quat(0 * t), 5.0, 6.0)
