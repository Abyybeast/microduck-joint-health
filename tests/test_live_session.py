"""The live session behind the web page and the console: rows, faults, commands, sequences."""

import math

import numpy as np
import pytest

from joint_health import policies
from joint_health import sim_runner as sr

pytestmark = pytest.mark.sim

pytest.importorskip("mujoco")
pytest.importorskip("bam")
pytest.importorskip("onnxruntime")
try:
    sr.upstream_dir()
except FileNotFoundError as error:
    pytest.skip(str(error), allow_module_level=True)

from joint_health.live import params as live_params  # noqa: E402
from joint_health.live.session import LiveSession  # noqa: E402

POLICY = policies.policy_path("velstand.onnx")
HAVE_POLICY = POLICY.is_file() and policies.sha256(POLICY) == policies.PINNED_SHA256["velstand.onnx"]
needs_policy = pytest.mark.skipif(not HAVE_POLICY, reason="velstand.onnx v11 is not in the cache")

SQUAT = {"mode": "gantry_squat", "command_delay": False}
HOLD = {"mode": "gantry_hold", "command_delay": False}


def test_a_row_every_20_ms_with_every_joint():
    live = LiveSession(SQUAT)
    live.advance_steps(40)
    rows = live.take_rows()
    assert [round(r["t"], 6) for r in rows] == [round(0.02 * k, 6) for k in range(1, 11)]
    for name in live.joint_names:
        for prefix in ("q_", "qt_", "tau_", "cu_", "fr_", "cu1_"):
            assert prefix + name in rows[-1]
    assert live.take_rows() == []  # taken once


def test_one_second_means_stay_empty_until_one_second_has_run():
    live = LiveSession(SQUAT)
    live.advance_steps(int(0.98 / 0.005))
    early = live.take_rows()[-1]
    assert early["v_fwd"] is None and early["cu1_left_knee"] is None and early["leg_cu1"] is None
    live.advance_steps(4)
    assert live.take_rows()[-1]["cu1_left_knee"] is not None


def test_row_heat_is_the_mean_of_its_four_steps():
    live = LiveSession(SQUAT)
    twin = sr.Session(live.session.scenario)
    live.advance_steps(8)
    steps = [twin.step() for _ in range(8)]
    rows = live.take_rows()
    knee = twin.joint_names.index("left_knee")
    expected = np.mean([s["copper_w"][knee] for s in steps[4:8]])
    assert rows[1]["cu_left_knee"] == pytest.approx(expected, rel=1e-4)  # rows carry 5 significant digits


def test_friction_fault_acts_only_inside_its_window():
    live = LiveSession(HOLD)
    live.set_faults([{"kind": "friction", "joint": "left_knee", "value": 5.0, "start": 0.1, "duration": 0.1}])
    live.advance_steps(10)  # t = 0.05
    assert live.session.friction_scale["left_knee"] == 1.0
    live.advance_steps(20)  # t = 0.15
    assert live.session.friction_scale["left_knee"] == 5.0
    live.advance_steps(20)  # t = 0.25
    assert live.session.friction_scale["left_knee"] == 1.0
    texts = [e["text"] for e in live.take_events()]
    assert any("left_knee friction x5" in t and "on" in t for t in texts)
    assert any("left_knee friction" in t and "off" in t for t in texts)


def test_mass_fault_without_duration_lasts_to_the_end_of_the_run():
    live = LiveSession(HOLD)
    live.set_faults([{"kind": "mass", "joint": None, "value": 0.2, "start": 0.05, "duration": 0}])
    live.advance_steps(40)
    assert live.session.extra_mass_kg == pytest.approx(0.2)


def test_bad_fault_rows_are_refused():
    live = LiveSession(HOLD)
    with pytest.raises(ValueError, match="unknown joint"):
        live.set_faults([{"kind": "friction", "joint": "tail", "value": 2.0, "start": 0, "duration": 0}])
    with pytest.raises(ValueError, match="negative"):
        live.set_faults([{"kind": "mass", "joint": None, "value": -0.1, "start": 0, "duration": 0}])
    with pytest.raises(ValueError, match="kind"):
        live.set_faults([{"kind": "rust", "joint": None, "value": 1.0, "start": 0, "duration": 0}])


def test_faults_stay_across_a_reset_and_start_again_from_zero():
    live = LiveSession(HOLD)
    live.set_faults([{"kind": "friction", "joint": "right_ankle", "value": 3.0, "start": 0.0, "duration": 0}])
    live.advance_steps(8)
    live.reset()
    assert live.session.t == 0.0
    live.advance_steps(4)
    assert live.session.friction_scale["right_ankle"] == 3.0


def test_reset_with_new_settings_rebuilds_the_run():
    live = LiveSession(SQUAT)
    live.advance_steps(8)
    live.reset({"mode": "gantry_hold"})
    assert live.settings["mode"] == "gantry_hold"
    assert not live.session.scenario.squat
    assert live.session.policy is None


def test_unknown_setting_is_refused():
    with pytest.raises(ValueError, match="unknown setting"):
        LiveSession({"mode": "gantry_hold", "warp": 9})


def test_command_needs_the_policy_mode():
    live = LiveSession(HOLD)
    with pytest.raises(ValueError, match="policy"):
        live.set_command(0.1, 0.0, 0.0)


def test_falling_over_pauses_the_run_with_an_alarm():
    live = LiveSession(HOLD)
    qadr = live.session._qadr
    half = math.radians(90.0) / 2  # lay the trunk on its side
    live.session.data.qpos[qadr + 3:qadr + 7] = (math.cos(half), math.sin(half), 0.0, 0.0)
    live.advance_steps(4)
    assert live.fallen
    alarms = [e for e in live.take_events() if e["level"] == "alarm"]
    assert alarms and "fell" in alarms[0]["text"]
    assert live.advance_steps(4) == 0  # a fallen duck waits for a reset


def test_off_feet_watch_uses_the_gate1_share_and_limit():
    from joint_health.live.session import OffFeetWatch

    watch = OffFeetWatch(rows=3)
    assert watch.update(4.0, 4.0) is None and watch.share is None  # window not full yet
    watch.update(4.0, 4.0)
    assert watch.update(4.0, 4.0) is None and watch.share == pytest.approx(0.0)
    assert watch.update(3.0, 4.0) == "down"  # 1 - 11/12 = 8 % > 5 %
    assert watch.update(4.0, 4.0) is None  # still 8 %
    watch.update(4.0, 4.0)
    assert watch.update(4.0, 4.0) is None and watch.share == pytest.approx(0.0)
    # back up only after a whole window at or under the limit, so one good row does not flap it
    assert watch.update(4.0, 4.0) is None
    assert watch.update(4.0, 4.0) == "up"


def test_off_feet_watch_does_not_flap_on_one_good_row():
    from joint_health.live.session import OffFeetWatch

    watch = OffFeetWatch(rows=3)
    watch.update(4.0, 4.0)
    watch.update(4.0, 4.0)
    assert watch.update(3.0, 4.0) == "down"  # 1 - 11/12 = 8.3 %
    watch.update(4.0, 4.0)
    watch.update(4.0, 4.0)  # the bad row leaves the window
    assert watch.update(4.0, 4.0) is None  # 0 %, good row 1 of 3
    assert watch.update(4.0, 4.0) is None  # good row 2 of 3
    assert watch.update(2.0, 4.0) is None  # 1 - 10/12 = 16.7 %: still down, no second "down"
    assert watch.down


def test_a_standing_duck_is_on_its_feet():
    live = LiveSession(HOLD)
    live.advance_steps(int(1.2 / 0.005))
    assert live.take_rows()[-1]["off_feet"] == pytest.approx(0.0, abs=0.01)
    assert not live.status()["down"]


def test_stats_wait_for_a_full_window():
    live = LiveSession(SQUAT)
    live.advance_steps(int(4.0 / 0.005))
    assert not live.stats()["ready"]
    live.advance_steps(int(1.2 / 0.005))
    stats = live.stats()
    assert stats["ready"] and stats["window_s"] == 5.0
    legs = [n for n in live.joint_names if n.startswith(("left_", "right_"))]
    assert stats["leg_copper_w"] == pytest.approx(sum(stats["copper_w"][n] for n in legs))
    assert stats["copper_w"]["left_knee"] > 0


def test_pose_has_every_body_and_servo_joint():
    live = LiveSession(HOLD)
    pose = live.pose()
    assert len(pose["body_pos"]) == live.session.model.nbody
    assert len(pose["joint_pos"]) == len(live.joint_names)
    assert pose["body_pos"][live.session.trunk][2] == pytest.approx(sr.HOME_TRUNK_Z, abs=0.01)


def test_advance_runs_whole_steps_and_carries_the_rest():
    live = LiveSession(HOLD)
    assert live.advance(0.012) == pytest.approx(0.010)
    assert live.advance(0.003) == pytest.approx(0.005)
    assert live.session.steps_done == 3


def test_init_message_carries_parameters_with_sources():
    live = LiveSession(HOLD)
    init = live.init_message()
    assert init["joints"] == list(live.joint_names)
    ids = {p["id"] for p in init["params"]}
    assert {"mode", "command_delay", "seed", "vin", "vin_drop_gain"} <= ids
    assert all(live_params.source_class(p["source"]) for p in init["params"])
    assert any(p["group"].startswith("Servo model") for p in init["params"])


def test_init_has_a_schematic_of_boxes_and_joint_chains():
    live = LiveSession(HOLD)
    schematic = live.init_message()["schematic"]
    names = [box["name"] for box in schematic["boxes"]]
    assert {"left_foot_collision", "right_foot_collision"} <= set(names)
    assert all(0 < box["body"] < live.session.model.nbody for box in schematic["boxes"])
    assert all(len(box["rot"]) == 9 and min(box["half"]) > 0 for box in schematic["boxes"])
    chained = {joint for chain in schematic["chains"] for joint in chain}
    assert chained == set(live.joint_names) - {"mouth"}


def test_every_source_has_a_known_class():
    for row in live_params.PARAMS + live_params.COMMANDS:
        assert live_params.source_class(row["source"]), row["id"]
    assert live_params.source_class("nonsense: made up") is None


@needs_policy
def test_command_is_clamped_to_the_trained_range():
    live = LiveSession()
    live.set_command(1.0, 0.0, -3.0)
    assert live.session.command == (0.3, 0.0, -1.5)
    assert any("limited" in e["text"] for e in live.take_events())


@needs_policy
def test_sequence_starts_from_a_reset_and_steps_its_commands():
    live = LiveSession()
    live.advance_steps(40)
    live.run_sequence("gate1_cycle")
    assert live.session.t == 0.0
    assert live.session.command == (0.0, 0.0, 0.0)
    live.advance_steps(int(5.02 / 0.005))
    assert live.session.command == (0.3, 0.0, 0.0)
    live.set_command(0.0, 0.0, 0.5)  # the operator takes over
    assert live.sequence is None


@needs_policy
def test_unknown_sequence_is_refused():
    live = LiveSession()
    with pytest.raises(ValueError, match="unknown sequence"):
        live.run_sequence("moonwalk")
