"""Runs driven by the upstream velstand policy (needs the pinned policy in cache/)."""

import dataclasses

import numpy as np
import pytest

from joint_health import gait, policies
from joint_health import sim_runner as sr

pytestmark = pytest.mark.sim

pytest.importorskip("mujoco")
pytest.importorskip("bam")
pytest.importorskip("onnxruntime")
try:
    sr.upstream_dir()
except FileNotFoundError as error:
    pytest.skip(str(error), allow_module_level=True)

POLICY = policies.policy_path("velstand.onnx")
if not (POLICY.is_file() and policies.sha256(POLICY) == policies.PINNED_SHA256["velstand.onnx"]):
    pytest.skip("velstand.onnx v11 is not in the cache: run `joint-health fetch-policy`",
                allow_module_level=True)

GRAVITY = 9.81
MOUTH_CLOSED = -0.0872664626  # rad, the daemon's idle mouth (infer_policy.MOUTH_CLOSED)
STEPS_PER_POLICY_STEP = 4  # 50 Hz policy over 5 ms physics steps


def _walk(name, command, duration_s, seed=0, **extra):
    return sr.Scenario(name=name, duration_s=duration_s, policy=str(POLICY), command=command,
                       command_delay=True, seed=seed, **extra)


@pytest.fixture(scope="module")
def walking():
    return sr.run(_walk("walk", (0.3, 0.0, 0.0), 8.0))


@pytest.fixture(scope="module")
def standing():
    return sr.run(_walk("stand", (0.0, 0.0, 0.0), 6.0))


def test_policy_walks_forward_at_a_forward_command(walking):
    assert not gait.fell(walking.trunk_up)
    assert gait.forward_speed(walking.t, walking.trunk_pos, walking.trunk_quat, 4.0, 8.0) > 0.05
    assert gait.net_travel(walking.t, walking.trunk_pos, 4.0, 8.0) > 0.2


def test_policy_stands_still_at_zero_command(standing):
    assert not gait.fell(standing.trunk_up)
    assert gait.net_travel(standing.t, standing.trunk_pos, 2.0, 6.0) < 0.03


def test_policy_run_has_no_gantry_so_the_floor_carries_the_weight(standing):
    weight = standing.total_mass_kg * GRAVITY
    later = standing.t >= 2.0

    assert not standing.gantry_force.any() and not standing.gantry_torque.any()
    assert standing.ground_force_z[later].mean() == pytest.approx(weight, rel=0.02)
    assert sr.off_foot_share(standing, 2.0, 6.0) == pytest.approx(0.0, abs=1e-9)


def test_policy_starts_from_its_home_pose_with_the_mouth_closed(standing):
    home = (0.0, -0.0873, -0.4579, -0.0049, 0.4530,
            0.3491, 0.3491, 0.0, 0.0, MOUTH_CLOSED,
            0.0, 0.0873, 0.4579, 0.0049, -0.4530)

    np.testing.assert_allclose(standing.q[0], home, atol=1e-6)


def test_recorded_target_is_the_policy_command_held_for_one_policy_step(walking):
    blocks = walking.q_target.reshape(-1, STEPS_PER_POLICY_STEP, walking.q_target.shape[1])

    assert np.all(blocks == blocks[:, :1, :])  # constant inside every 20 ms block
    assert np.abs(np.diff(blocks[:, 0, :], axis=0)).max() > 0.01  # and new in the next one


def test_mouth_holds_closed_under_a_policy_without_a_mouth(walking):
    mouth = walking.joint_names.index("mouth")

    assert np.all(walking.q_target[:, mouth] == pytest.approx(MOUTH_CLOSED))


def test_trunk_quaternion_agrees_with_the_recorded_trunk_axis(walking):
    w, x, y, z = walking.trunk_quat.T
    up = np.stack([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)], axis=-1)

    np.testing.assert_allclose(up, walking.trunk_up, atol=1e-9)


def test_meta_names_the_policy_and_its_layout(walking):
    policy = walking.meta["policy"]

    assert policy["file"] == "velstand.onnx"
    assert policy["sha256"] == policies.PINNED_SHA256["velstand.onnx"]
    assert (policy["obs_len"], policy["action_len"], policy["command_len"]) == (61, 14, 13)
    assert walking.meta["command_delay"] == {"min_steps": 3, "max_steps": 6, "seed": 0}
    assert walking.meta["gantry"] is None


def test_same_seed_repeats_a_policy_run_and_another_seed_changes_it():
    first, again, other = (sr.run(_walk("w", (0.3, 0.0, 0.0), 2.0, seed=s)) for s in (0, 0, 1))

    np.testing.assert_array_equal(first.torque, again.torque)
    assert not np.array_equal(first.torque, other.torque)


def test_command_delay_changes_the_motion_but_not_the_command():
    plain = sr.run(sr.Scenario(name="squat", duration_s=1.0, squat=True))
    delayed = sr.run(sr.Scenario(name="squat", duration_s=1.0, squat=True, command_delay=True, seed=3))

    np.testing.assert_array_equal(delayed.q_target, plain.q_target)
    assert not np.array_equal(delayed.torque, plain.torque)
    assert plain.meta["command_delay"] is None


def test_saved_policy_run_loads_back_identical(tmp_path, walking):
    loaded = sr.RunResult.load(walking.save(tmp_path / "walk.npz"))

    assert loaded.scenario == walking.scenario
    assert loaded.meta == walking.meta
    for field in dataclasses.fields(walking):
        value = getattr(walking, field.name)
        if isinstance(value, np.ndarray):
            np.testing.assert_array_equal(getattr(loaded, field.name), value, err_msg=field.name)


def test_a_policy_run_cannot_follow_the_open_loop_squat_too():
    with pytest.raises(ValueError, match="squat"):
        sr.run(_walk("both", (0.3, 0.0, 0.0), 1.0, squat=True))


def test_a_policy_run_needs_a_step_that_divides_the_policy_period():
    with pytest.raises(ValueError, match="policy period"):
        sr.run(_walk("odd step", (0.0, 0.0, 0.0), 1.0, timestep=0.003))
