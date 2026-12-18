"""The console's view of the live run, built from the server's messages (no Qt needed)."""

import pytest

from joint_health.console.feed import CALLOUT_JOINTS, Feed
from joint_health.live import server
from joint_health.live.session import LiveSession

pytestmark = pytest.mark.sim

HOLD = {"mode": "gantry_hold"}


@pytest.fixture(scope="module")
def controller():
    try:
        return server.Controller(LiveSession(HOLD))
    except FileNotFoundError as error:
        pytest.skip(str(error))


def _flush(controller, seconds):
    controller.clients = 1
    controller.live.advance_steps(int(round(seconds / 0.005)))
    return controller.flush()


def test_init_sets_joints_servos_and_clears_the_last_run(controller):
    feed = Feed()
    changed = feed.apply(controller.init())
    assert "init" in changed
    assert len(feed.joints) == 15
    assert feed.servo["left_knee"] == "xl330m288t-MG" and feed.servo["left_ankle"] == "xl330"
    assert feed.last_row is None and not feed.history


def test_kpis_stay_empty_until_the_five_second_window_is_full(controller):
    feed = Feed()
    feed.apply(controller.init())
    feed.apply(_flush(controller, 1.0))
    assert feed.kpis()["leg_copper_w"] is None and feed.kpis()["max_tilt_deg"] is None


def test_callouts_carry_the_one_second_heat_and_the_torque_of_each_leg_joint(controller):
    feed = Feed()
    feed.apply(controller.init())
    for _ in range(3):
        feed.apply(_flush(controller, 0.5))
    callouts = feed.callouts()
    assert [c["joint"] for c in callouts] == list(CALLOUT_JOINTS)
    knee = next(c for c in callouts if c["joint"] == "left_knee")
    assert knee["copper_w"] == feed.last_row["cu1_left_knee"]
    assert knee["torque_nm"] == feed.last_row["tau_left_knee"]
    assert len(knee["anchor"]) == 3


def test_callouts_and_the_joint_table_carry_the_model_temperature(controller):
    feed = Feed()
    feed.apply(controller.init())
    for _ in range(3):
        feed.apply(_flush(controller, 0.5))
    knee = next(c for c in feed.callouts() if c["joint"] == "left_knee")
    assert knee["temp_c"] == feed.last_row["T_left_knee"]
    row = next(r for r in feed.joint_table() if r["joint"] == "left_knee")
    assert row["temp_c"] == feed.last_row["T_left_knee"]
    assert row["steady_5s_c"] is None and row["time_to_limit_s"] is None  # no 5 s window yet
    assert feed.limit_c() == 70.0


def test_hottest_servo_is_read_from_the_last_row(controller):
    feed = Feed()
    feed.apply(controller.init())
    assert feed.hottest() == (None, None)
    feed.apply(_flush(controller, 0.5))
    joint, temp = feed.hottest()
    assert temp == max(feed.last_row["T_" + j] for j in feed.joints)
    assert feed.last_row["T_" + joint] == temp


def test_history_keeps_the_last_sixty_seconds_only(controller):
    feed = Feed(history_s=1.0)
    feed.apply(controller.init())
    for _ in range(4):
        feed.apply(_flush(controller, 0.5))
    ts = [row["t"] for row in feed.history]
    assert ts[-1] - ts[0] <= 1.0 + 1e-9


def test_joint_table_has_a_row_per_servo_with_dashes_for_what_is_not_known_yet(controller):
    feed = Feed()
    feed.apply(controller.init())
    table = feed.joint_table()
    assert [r["joint"] for r in table] == feed.joints
    assert all(r["copper_5s_w"] is None for r in table)  # no 5 s mean yet


def test_events_arrive_newest_last_and_a_rejected_command_shows_as_a_warning(controller):
    feed = Feed()
    feed.apply(controller.init())
    feed.apply({"type": "msg", "text": "command rejected: speed 3 is not one of 0.25, 0.5, 1, 2, 4"})
    assert feed.events[-1]["level"] == "warn" and "rejected" in feed.events[-1]["text"]


def test_acks_are_kept_by_command_id():
    feed = Feed()
    assert "ack" in feed.apply({"type": "ack", "id": 4, "command": "reset", "ok": True, "text": "accepted"})
    assert feed.acks[4]["ok"] and feed.last_ack["command"] == "reset"


def test_link_state_comes_from_the_link_thread():
    feed = Feed()
    feed.apply({"type": "link", "state": "disconnected", "text": "connection refused"})
    assert feed.link == "disconnected"


def test_run_state_reads_fell_before_off_its_feet_before_paused():
    feed = Feed()
    feed.status = {"fallen": False, "down": True}
    feed.paused = True
    assert feed.run_state() == ("Off its feet", "bad")
    feed.status = {"fallen": True, "down": True}
    assert feed.run_state() == ("Fell", "bad")
    feed.status = {"fallen": False, "down": False}
    assert feed.run_state() == ("Paused", "warn")
