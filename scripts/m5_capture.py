"""Capture footage for the explainer video: frames of the live page, the replay page, the console.

Usage:
  python scripts/m5_capture.py live    --out media/raw/live    [--seconds 20] [--fps 10]
  python scripts/m5_capture.py replay  --out media/raw/replay  --run RUN_ID [--from 100 --to 900 --step 3]
  python scripts/m5_capture.py console --out media/raw/console [--seconds 20] [--fps 10]

Each writes numbered frames (frame_00000.png, ...) and frames.json (size, frame rate, what
was shown). The browser captures need the optional "media" tools (Playwright for Python) and
Playwright's headless browser, installed once with `playwright install chromium-headless-shell`.
`--channel chrome` drives an installed Google Chrome instead; on macOS over SSH that one starts
but never answers, outside the desktop session.
The console capture runs `joint-health console --record` offscreen. The console draws the
upstream duck meshes (Pollen Robotics, CC BY-NC-SA 4.0): a video using its frames must credit
them and link the licence (PLAN.md section 10); scripts/m5_video.py adds that line.

Nothing here changes a result: every frame shows the simulation or the exported test runs.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SIZE = {"width": 1600, "height": 900}


def free_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def static_server(folder: Path):
    """The replay site on a local port, for as long as the block runs."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", free_port()), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    finally:
        httpd.shutdown()


@contextlib.contextmanager
def live_server():
    """`joint-health live` on a free port, stopped when the block ends."""
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "joint_health.cli", "live", "--port", str(port)],
                            cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request

        for _ in range(120):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("the live server did not start")
        yield f"http://127.0.0.1:{port}/"
    finally:
        proc.terminate()
        proc.wait(timeout=20)


CHANNEL = None  # None: Playwright's headless shell; "chrome": the installed Google Chrome


@contextlib.contextmanager
def chrome_page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, timeout=60_000, **({"channel": CHANNEL} if CHANNEL else {}))
        page = browser.new_page(viewport=SIZE, device_scale_factor=1.2)
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            yield page, errors
        finally:
            browser.close()


def write_meta(out: Path, **meta):
    (out / "frames.json").write_text(json.dumps(meta, indent=1), encoding="utf-8", newline="\n")


def capture_live(out: Path, seconds: float, fps: float):
    """The live page while the duck runs GATE 1's walking sequence, sampled at fps."""
    with live_server() as url, chrome_page() as (page, errors):
        page.goto(url)
        page.wait_for_selector('button[data-seq="walk"]', timeout=60_000)
        page.click('button[data-seq="walk"]')
        page.wait_for_timeout(1500)
        n, t0 = 0, time.perf_counter()
        while n < seconds * fps:
            due = t0 + n / fps
            time.sleep(max(0.0, due - time.perf_counter()))
            page.screenshot(path=str(out / f"frame_{n:05d}.png"))
            n += 1
        wall = time.perf_counter() - t0
        if errors:
            raise RuntimeError(f"console errors on the live page: {errors[:3]}")
    write_meta(out, source="live page, walk sequence", frames=n, fps=fps, wall_s=round(wall, 1),
               note="frames taken at wall-clock times; the simulation runs at real time")


def capture_replay(out: Path, run: str, start: float, stop: float, step: float, joint: str | None):
    """The replay page, one frame per `step` seconds of run time, set through replay.setTime."""
    with static_server(REPO / "site") as url, chrome_page() as (page, errors):
        query = f"?run={run}&t={start}" + (f"&joint={joint}" if joint else "")
        page.goto(url + query)
        page.wait_for_function("window.replayReady === true", timeout=60_000)
        n, t = 0, start
        while t <= stop + 1e-9:
            page.evaluate(f"replay.setTime({t})")
            page.screenshot(path=str(out / f"frame_{n:05d}.png"))
            n, t = n + 1, t + step
        if errors:
            raise RuntimeError(f"console errors on the replay page: {errors[:3]}")
    write_meta(out, source=f"replay page, {run}", frames=n, run_seconds_per_frame=step, start_s=start, stop_s=stop)


def capture_console(out: Path, seconds: float, fps: float):
    env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    cmd = [sys.executable, "-m", "joint_health.cli", "console", "--sequence", "walk", "--port", str(free_port()),
           "--record", str(out), "--record-fps", str(fps), "--record-seconds", str(seconds), "--screenshot-after", "3",
           "--record-size", "1920x1080"]
    t0 = time.perf_counter()
    subprocess.run(cmd, cwd=REPO, env=env, check=True, timeout=600)
    n = len(list(out.glob("frame_*.png")))
    write_meta(out, source="console, walk sequence", frames=n, fps=fps, wall_s=round(time.perf_counter() - t0, 1),
               credit="Duck meshes: Pollen Robotics, CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("live", "replay", "console"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--run", default="test-071-walk-poor_cooling")
    ap.add_argument("--joint")
    ap.add_argument("--from", dest="start", type=float, default=100.0)
    ap.add_argument("--to", dest="stop", type=float, default=900.0)
    ap.add_argument("--step", type=float, default=3.0)
    ap.add_argument("--channel", help="browser channel for Playwright, e.g. chrome (default: its headless shell)")
    args = ap.parse_args(argv)
    global CHANNEL
    CHANNEL = args.channel
    args.out.mkdir(parents=True, exist_ok=True)
    for old in args.out.glob("frame_*.png"):  # frames of an earlier capture into the same folder
        old.unlink()
    if args.what == "live":
        capture_live(args.out, args.seconds, args.fps)
    elif args.what == "replay":
        capture_replay(args.out, args.run, args.start, args.stop, args.step, args.joint)
    else:
        capture_console(args.out, args.seconds, args.fps)
    print(f"{args.what}: {len(list(args.out.glob('frame_*.png')))} frames in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
