"""The local server that runs the live session for the web page and the console."""

import json
import threading
import time
import urllib.request

import pytest

from joint_health import policies
from joint_health import sim_runner as sr

pytestmark = pytest.mark.sim

pytest.importorskip("mujoco")
pytest.importorskip("bam")
pytest.importorskip("onnxruntime")
pytest.importorskip("tornado")
try:
    sr.upstream_dir()
except FileNotFoundError as error:
    pytest.skip(str(error), allow_module_level=True)

from joint_health.live import server  # noqa: E402
from joint_health.live.session import LiveSession  # noqa: E402

POLICY = policies.policy_path("velstand.onnx")
HAVE_POLICY = POLICY.is_file() and policies.sha256(POLICY) == policies.PINNED_SHA256["velstand.onnx"]
needs_policy = pytest.mark.skipif(not HAVE_POLICY, reason="velstand.onnx v11 is not in the cache")

HOLD = {"mode": "gantry_hold", "command_delay": False}


def _controller(settings=HOLD):
    return server.Controller(LiveSession(settings))


def test_tick_runs_wall_time_times_speed():
    c = _controller()
    c.handle({"type": "speed", "value": 2})
    c.tick(0.01)
    assert c.live.session.t == pytest.approx(0.02)


def test_pause_stops_the_clock_and_resume_goes_on():
    c = _controller()
    c.handle({"type": "pause", "value": True})
    c.tick(0.05)
    assert c.live.session.t == 0.0
    c.handle({"type": "pause", "value": False})
    c.tick(0.01)
    assert c.live.session.t == pytest.approx(0.01)


def test_a_long_stall_does_not_make_the_simulation_jump():
    c = _controller()
    c.tick(2.0)
    assert c.live.session.t == pytest.approx(server.MAX_TICK_S)


def test_speed_outside_the_menu_is_refused():
    c = _controller()
    with pytest.raises(ValueError, match="speed"):
        c.handle({"type": "speed", "value": 50})


def test_unknown_message_is_refused():
    c = _controller()
    with pytest.raises(ValueError, match="unknown message"):
        c.handle({"type": "teleport"})


def test_rows_go_out_once_and_are_dropped_with_no_one_watching():
    c = _controller()
    c.clients = 1
    c.tick(0.04)
    first = c.flush()
    assert first["type"] == "rows" and len(first["rows"]) == 2
    assert c.flush()["rows"] == []
    c.clients = 0
    c.tick(0.04)
    c.flush()
    c.clients = 1
    assert c.flush()["rows"] == []


def test_flush_carries_status_pose_and_events():
    c = _controller()
    c.clients = 1
    c.handle({"type": "faults", "rows": [
        {"kind": "mass", "joint": None, "value": 0.1, "start": 0.0, "duration": 0}]})
    c.tick(0.02)
    out = c.flush()
    assert out["status"]["extra_mass_kg"] == pytest.approx(0.1)
    assert len(out["pose"]["body_pos"]) == c.live.session.model.nbody
    assert any("mass on the trunk" in e["text"] for e in out["events"])
    assert out["paused"] is False and out["speed"] == 1


def test_reset_answers_with_a_fresh_init_for_everyone():
    c = _controller()
    c.tick(0.04)
    out = c.handle({"type": "reset", "settings": {"mode": "gantry_squat"}})
    assert out[0]["type"] == "init" and out[0]["settings"]["mode"] == "gantry_squat"
    assert c.live.session.t == 0.0


def test_init_lists_recent_events():
    c = _controller()
    c.handle({"type": "faults", "rows": []})
    c.flush()
    assert any("scenario" in e["text"] for e in c.init()["events"])


def test_stop_halts_a_gantry_run():
    c = _controller()
    c.handle({"type": "stop"})
    assert c.paused


@needs_policy
def test_input_sets_the_command_and_stop_zeroes_it():
    c = server.Controller(LiveSession())
    c.handle({"type": "input", "vx": 0.2, "vy": 0.0, "wz": 0.5})
    assert c.live.session.command == (0.2, 0.0, 0.5)
    c.handle({"type": "stop"})
    assert c.live.session.command == (0.0, 0.0, 0.0)
    assert not c.paused  # the duck stands on its own; stopping is a zero command


def test_report_reads_the_committed_gate_summaries():
    report = server.report(_controller())
    assert report["gate0"]["gate"] == "GATE 0"
    assert report["gate1"]["gate"] == "GATE 1"
    assert report["gate2"]["gate"] == "GATE 2" and report["gate2"]["verdict"]["passed"]
    assert report["meta"]["mujoco"] == "4.2.0"
    assert report["provenance"]
    assert report["golden"]["cases"]


def test_server_end_to_end_over_http_and_websocket():
    websockets = pytest.importorskip("websockets.sync.client")
    port = server.free_port()
    running = server.serve_in_thread(LiveSession(HOLD), port=port)
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(base + "/") as page:
            assert page.headers["Cache-Control"].startswith("no-cache")
            html = page.read()
            assert b"Microduck" in html
            assert b'rel="icon"' in html      # else every browser asks for /favicon.ico and logs a 404
        with urllib.request.urlopen(base + "/api/hello") as hello:
            assert json.load(hello)["app"] == server.APP_ID
        with websockets.connect(f"ws://127.0.0.1:{port}/ws") as ws:
            init = json.loads(ws.recv(timeout=10))
            assert init["type"] == "init" and len(init["joints"]) == 15
            ws.send(json.dumps({"type": "teleport"}))
            deadline, rows, refused = time.time() + 10, [], False
            while time.time() < deadline and not (rows and refused):
                msg = json.loads(ws.recv(timeout=10))
                if msg["type"] == "rows":
                    rows += msg["rows"]
                elif msg["type"] == "msg" and "rejected" in msg["text"]:
                    refused = True
            assert rows and refused
    finally:
        running.stop()
    assert not any(t.name == "joint-health-stepper" and t.is_alive() for t in threading.enumerate())


def test_a_command_with_an_id_gets_an_acknowledge_for_its_sender():
    websockets = pytest.importorskip("websockets.sync.client")
    port = server.free_port()
    running = server.serve_in_thread(LiveSession(HOLD), port=port)
    try:
        with websockets.connect(f"ws://127.0.0.1:{port}/ws") as ws:
            assert json.loads(ws.recv(timeout=10))["type"] == "init"
            ws.send(json.dumps({"type": "pause", "value": True, "id": 7}))
            ws.send(json.dumps({"type": "speed", "value": 3, "id": 8}))
            acks, deadline = {}, time.time() + 10
            while time.time() < deadline and len(acks) < 2:
                msg = json.loads(ws.recv(timeout=10))
                if msg["type"] == "ack":
                    acks[msg["id"]] = msg
            assert acks[7]["ok"] and acks[7]["command"] == "pause"
            assert not acks[8]["ok"] and "speed" in acks[8]["text"]
    finally:
        running.stop()
