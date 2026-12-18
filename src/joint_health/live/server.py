"""Local server for the live simulation: steps it in real time and streams it over /ws.

    joint-health live [--port 8770] [--open]

One simulation, any number of viewers: the web page (served from ``joint_health/web``)
and the desktop console both connect to ``/ws``. Every viewer sees the same run, and a
command from one shows in the others.

Protocol (JSON, one object per message):
  server -> viewer  init {joints, bodies, params, ..., status, pose, events}  (on connect and after a reset)
                    rows {rows, events, status, pose, stats?, rt, paused, speed}  (about 30 Hz)
                    msg {text}  (a refused command)
  viewer -> server  input {vx, vy, wz} | stop | faults {rows} | sequence {name}
                    reset {settings?} | pause {value} | speed {value}

The server listens on 127.0.0.1 only and accepts websocket connections from local pages only.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import socket
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlparse

from .. import golden
from . import params as P
from .session import LiveSession

APP_ID = "microduck-joint-health"
DEFAULT_PORT = 8770
SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0)
MAX_TICK_S = 0.05  # a stall longer than this does not make the simulation jump ahead
FLUSH_MS = 33
STATS_EVERY = 8  # flushes between two statistics updates: about 4 Hz
WEB_DIR = Path(__file__).resolve().parents[1] / "web"
REPO = Path(__file__).resolve().parents[3]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

log = logging.getLogger(__name__)


class Controller:
    """The live session and the server state around it; every method takes the lock."""

    def __init__(self, live: LiveSession):
        self.live = live
        self.lock = threading.RLock()
        self.paused = False
        self.speed = 1.0
        self.rt = 1.0
        self.clients = 0
        self.recent: deque = deque(maxlen=200)
        self._flushes = 0
        self._stats = None

    def init(self) -> dict:
        with self.lock:
            message = self.live.init_message()
            message.update(app=APP_ID, paused=self.paused, speed=self.speed, speeds=list(SPEEDS),
                           events=list(self.recent))
            return message

    def handle(self, message: dict) -> list[dict]:
        """Apply one viewer message; returns messages for every viewer. Raises ValueError on a bad one."""
        kind = message.get("type")
        with self.lock:
            live = self.live
            if kind == "input":
                live.set_command(float(message.get("vx", 0.0)), float(message.get("vy", 0.0)),
                                 float(message.get("wz", 0.0)))
            elif kind == "stop":
                if live.session.policy is not None:
                    live.set_command(0.0, 0.0, 0.0, source="stop")
                else:
                    self.paused = True
                    live._event("info", "stop: run paused")
            elif kind == "faults":
                live.set_faults(list(message.get("rows", [])))
            elif kind == "sequence":
                live.run_sequence(str(message.get("name")))
                self.paused = False
                self._stats = None
                return [self.init()]
            elif kind == "reset":
                live.reset(message.get("settings") or None)
                self.paused = False
                self._stats = None
                return [self.init()]
            elif kind == "pause":
                self.paused = bool(message.get("value"))
            elif kind == "speed":
                value = float(message.get("value"))
                if value not in SPEEDS:
                    raise ValueError(f"speed {value:g} is not one of {', '.join(f'{s:g}' for s in SPEEDS)}")
                self.speed = value
            else:
                raise ValueError(f"unknown message type {kind!r}")
        return []

    def tick(self, wall_s: float, budget_s: float = math.inf) -> float:
        """Advance by ``wall_s`` of wall time times the speed; returns the simulated seconds run."""
        wall = min(MAX_TICK_S, wall_s)
        with self.lock:
            if self.paused or wall <= 0:
                return 0.0
            want = wall * self.speed
            done = self.live.advance(want, budget_s)
            self.rt = 0.9 * self.rt + 0.1 * (done / want)
            return done

    def flush(self) -> dict:
        with self.lock:
            rows = self.live.take_rows()
            events = self.live.take_events()
            self.recent.extend(events)
            if self.clients == 0:
                rows = []  # nobody is watching: keep memory flat
            out = {"type": "rows", "rows": rows, "events": events, "status": self.live.status(),
                   "pose": self.live.pose(), "rt": round(self.rt, 3), "paused": self.paused,
                   "speed": self.speed}
            if self._stats is None or self._flushes % STATS_EVERY == 0:
                self._stats = self.live.stats()
                out["stats"] = self._stats
            self._flushes += 1
            return out


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def report(controller: Controller) -> dict:
    """What the Report tab shows: the committed GATE results and this run's setup and sources."""
    with controller.lock:
        live = controller.live
        rows = live.param_rows()
        meta = live.meta()
    return {
        "gate0": _load(REPO / "results" / "gate0" / "summary.json"),
        "gate1": _load(REPO / "results" / "gate1" / "summary.json"),
        "gate2": _load(REPO / "results" / "gate2" / "summary.json"),
        "meta": meta,
        "params": rows,
        "commands": P.COMMANDS,
        "provenance": P.provenance(rows + P.COMMANDS),
        "golden": {
            "recorded_at": golden.RECORDED_AT, "recorded_on": list(golden.RECORDED_ON),
            "test": "tests/test_session.py::test_run_is_bit_for_bit_the_recorded_run",
            "cases": [{"name": k, "description": d, "sha256": h} for k, (_, d, h) in golden.cases().items()],
        },
    }


# ---- Tornado -------------------------------------------------------------------------------
def make_app(controller: Controller, hub: set):
    import tornado.ioloop
    import tornado.web
    import tornado.websocket

    class NoCache(tornado.web.StaticFileHandler):
        def set_extra_headers(self, path):
            self.set_header("Cache-Control", "no-cache, no-store, must-revalidate")

    class Index(tornado.web.RequestHandler):
        def get(self):
            self.set_header("Content-Type", "text/html; charset=utf-8")
            self.set_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.write((WEB_DIR / "index.html").read_bytes())

    class Hello(tornado.web.RequestHandler):
        def get(self):
            self.write({"app": APP_ID})

    class Report(tornado.web.RequestHandler):
        def get(self):
            self.set_header("Cache-Control", "no-cache")
            self.set_header("Content-Type", "application/json")
            self.write(json.dumps(report(controller)))

    class Socket(tornado.websocket.WebSocketHandler):
        def check_origin(self, origin):
            return (urlparse(origin).hostname or "") in LOCAL_HOSTS

        def open(self):
            hub.add(self)
            with controller.lock:
                controller.clients = len(hub)
            self.write_message(json.dumps(controller.init()))

        def on_close(self):
            hub.discard(self)
            with controller.lock:
                controller.clients = len(hub)

        def on_message(self, raw):
            # a command may carry an id; its sender then gets an ack (the console shows one per command)
            msg_id, kind = None, "?"
            try:
                msg = json.loads(raw)
                msg_id, kind = msg.get("id"), msg.get("type", "?")
                out = controller.handle(msg)
            except Exception as error:  # a bad message must not stop the server
                self.write_message(json.dumps({"type": "msg", "text": f"command rejected: {error}"}))
                if msg_id is not None:
                    self.write_message(json.dumps({"type": "ack", "id": msg_id, "command": kind, "ok": False,
                                                   "text": str(error)}))
                return
            if msg_id is not None:
                self.write_message(json.dumps({"type": "ack", "id": msg_id, "command": kind, "ok": True,
                                               "text": "accepted"}))
            for message in out:
                _broadcast(hub, json.dumps(message))

    app = tornado.web.Application([
        (r"/", Index),
        (r"/static/(.*)", NoCache, {"path": str(WEB_DIR)}),
        (r"/ws", Socket),
        (r"/api/hello", Hello),
        (r"/api/report", Report),
    ])

    def flush():
        message = json.dumps(controller.flush())
        _broadcast(hub, message)

    tornado.ioloop.PeriodicCallback(flush, FLUSH_MS).start()
    return app


def _broadcast(hub: set, message: str) -> None:
    import tornado.websocket

    for client in list(hub):
        try:
            client.write_message(message)
        except tornado.websocket.WebSocketClosedError:
            hub.discard(client)


class Stepper(threading.Thread):
    """Advances the simulation by wall time. Named _halt, not _stop: Thread already uses _stop."""

    def __init__(self, controller: Controller, period: float = 0.005):
        super().__init__(name="joint-health-stepper", daemon=True)
        self.controller, self.period, self._halt = controller, period, threading.Event()

    def run(self) -> None:
        last = time.perf_counter()
        while not self._halt.is_set():
            now = time.perf_counter()
            wall, last = now - last, now
            try:
                self.controller.tick(wall, budget_s=0.8 * self.period)
            except Exception as error:  # keep the server up and say what stopped the run
                log.exception("simulation step failed")
                with self.controller.lock:
                    self.controller.paused = True
                    self.controller.live._event("alarm", f"simulation stopped: {error}")
            time.sleep(max(0.0, self.period - (time.perf_counter() - now)))

    def halt(self) -> None:
        self._halt.set()


class Running:
    """A server and its stepper running in background threads; ``stop()`` ends both."""

    def __init__(self, controller: Controller, port: int, host: str):
        self.controller, self.port, self.host = controller, port, host
        self.url = f"http://localhost:{port}/"
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self.thread = threading.Thread(target=self._serve, name="joint-health-server", daemon=True)
        self.thread.start()
        self._ready.wait(15)
        if self._error is not None:
            raise self._error
        self.stepper = Stepper(controller)
        self.stepper.start()

    def _serve(self) -> None:
        import tornado.ioloop

        asyncio.set_event_loop(asyncio.new_event_loop())
        self.loop = tornado.ioloop.IOLoop.current()
        try:
            self.http = make_app(self.controller, set()).listen(self.port, self.host)
        except BaseException as error:
            self._error = error
            self._ready.set()
            return
        self._ready.set()
        self.loop.start()
        self.http.stop()
        self.loop.close(all_fds=True)

    def stop(self) -> None:
        self.stepper.halt()
        self.stepper.join(5)
        self.loop.add_callback(self.loop.stop)
        self.thread.join(10)

    def wait(self) -> None:
        """Block until Ctrl+C."""
        try:
            while self.thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()


def serve_in_thread(live: LiveSession, port: int = DEFAULT_PORT, host: str = "127.0.0.1") -> Running:
    return Running(Controller(live), port, host)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def ours_on(port: int, timeout: float = 1.0) -> bool:
    """True when this app's server already answers on ``port``."""
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/hello", timeout=timeout) as reply:
            return json.load(reply).get("app") == APP_ID
    except (OSError, ValueError):
        return False
