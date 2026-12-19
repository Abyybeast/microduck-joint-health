"""The console's link: a websocket client in a worker thread, so the window never waits on the network."""

import queue
import threading
import time

import pytest

from joint_health.console.link import Link
from joint_health.live import server
from joint_health.live.session import LiveSession

pytestmark = pytest.mark.sim


def _drain(link, until, timeout=10.0):
    got, deadline = [], time.time() + timeout
    while time.time() < deadline:
        try:
            msg = link.inbox.get(timeout=0.2)
        except queue.Empty:
            continue
        got.append(msg)
        if until(got):
            break
    return got


def test_link_receives_the_stream_and_gets_an_ack_for_each_command():
    pytest.importorskip("websockets")
    pytest.importorskip("tornado")  # the live server the link talks to (extra "live")
    port = server.free_port()
    try:
        running = server.serve_in_thread(LiveSession({"mode": "gantry_hold"}), port=port)
    except FileNotFoundError as error:
        pytest.skip(str(error))
    link = Link(f"ws://127.0.0.1:{port}/ws")
    try:
        got = _drain(link, lambda g: any(m["type"] == "init" for m in g) and any(m["type"] == "rows" for m in g))
        assert any(m["type"] == "link" and m["state"] == "connected" for m in got)
        ident = link.send({"type": "pause", "value": True})
        got = _drain(link, lambda g: any(m["type"] == "ack" and m["id"] == ident for m in g))
        ack = next(m for m in got if m["type"] == "ack" and m["id"] == ident)
        assert ack["ok"] and ack["command"] == "pause"
    finally:
        link.stop()
        running.stop()
    assert not any(t.name == "joint-health-link" and t.is_alive() for t in threading.enumerate())


def test_link_reports_a_server_that_is_not_there():
    pytest.importorskip("websockets")
    link = Link(f"ws://127.0.0.1:{server.free_port()}/ws", retry_s=0.2)
    try:
        got = _drain(link, lambda g: any(m["type"] == "link" and m["state"] == "disconnected" for m in g),
                     timeout=5)
        assert any(m["type"] == "link" and m["state"] == "disconnected" for m in got)
    finally:
        link.stop()
