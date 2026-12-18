"""The console's link to the live server: a websocket client in a worker thread.

Messages from the server land on ``inbox`` (a ``queue.Queue``) that the window reads on a timer;
commands go out through ``send``, which never blocks. Each command carries an id, and the server
answers its sender with an ack for that id. The link reconnects by itself and reports its state
on the inbox as ``{"type": "link", "state": "connected" | "disconnected"}``.
"""

from __future__ import annotations

import itertools
import json
import queue
import threading


class Link:
    def __init__(self, url: str, retry_s: float = 1.0):
        self.url, self.retry_s = url, retry_s
        self.inbox: queue.Queue = queue.Queue()
        self._out: queue.Queue = queue.Queue()
        self._ids = itertools.count(1)
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run, name="joint-health-link", daemon=True)
        self._thread.start()

    def send(self, message: dict) -> int:
        """Queue a command; returns the id its ack will carry."""
        ident = next(self._ids)
        self._out.put(dict(message, id=ident))
        return ident

    def stop(self, timeout: float = 3.0) -> None:
        self._halt.set()
        self._thread.join(timeout)

    def _run(self) -> None:
        from websockets.exceptions import ConnectionClosed
        from websockets.sync.client import connect

        connected = None
        while not self._halt.is_set():
            try:
                with connect(self.url, open_timeout=3, max_size=None) as ws:
                    connected = True
                    self.inbox.put({"type": "link", "state": "connected", "text": self.url})
                    while not self._halt.is_set():
                        while True:
                            try:
                                ws.send(json.dumps(self._out.get_nowait()))
                            except queue.Empty:
                                break
                        try:
                            raw = ws.recv(timeout=0.02)
                        except TimeoutError:
                            continue
                        self.inbox.put(json.loads(raw))
            except (OSError, ConnectionClosed, TimeoutError) as error:
                if connected is not False:  # say it once per outage, not once per retry
                    self.inbox.put({"type": "link", "state": "disconnected", "text": str(error) or type(error).__name__})
                connected = False
                self._halt.wait(self.retry_s)
