"""Command line entry point: ``joint-health``.

``run``, ``fetch-policy``, ``live`` (the local server behind the web page) and
``console`` (the desktop app) exist so far. ``inject``, ``evaluate`` and ``export``
come with the later milestones of PLAN.md.
"""

from __future__ import annotations

import argparse

from . import evaluate, policies
from . import sim_runner as sr

_DEFAULTS = sr.Scenario(name="")


def _friction(text: str):
    joint, sep, factor = text.partition("=")
    try:
        if not (sep and joint):
            raise ValueError
        return joint, float(factor)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected JOINT=FACTOR, got {text!r}") from None


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="joint-health",
        description="Simulated joint health monitoring for the Microduck robot.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser(
        "fetch-policy", help="download a policy of the pinned upstream set into cache/"
    )
    fetch.add_argument("--file", default="velstand.onnx",
                       help="file of the set (default: %(default)s)")
    run = commands.add_parser(
        "run", help="simulate one headless run, on the virtual gantry or driven by a policy"
    )
    run.add_argument("--name", help="scenario name (default: standing, squat or policy)")
    run.add_argument("--squat", action="store_true", help="1 Hz open-loop squat instead of standing")
    run.add_argument("--policy", nargs="?", const=str(policies.policy_path("velstand.onnx")),
                     metavar="ONNX",
                     help="drive the joints with an ONNX policy instead of the gantry; "
                          "without a file, the pinned velstand.onnx (see fetch-policy)")
    run.add_argument("--vx", type=float, metavar="M/S", help="forward speed command (policy only)")
    run.add_argument("--vy", type=float, metavar="M/S", help="sideways speed command (policy only)")
    run.add_argument("--wz", type=float, metavar="RAD/S", help="turn rate command (policy only)")
    run.add_argument("--command-delay", action=argparse.BooleanOptionalAction,
                     help="upstream BAM command delay of 3 to 6 physics steps "
                          "(default: on with a policy, off without)")
    run.add_argument("--seed", type=int, default=_DEFAULTS.seed,
                     help="seed of the command delay draws (default: %(default)s)")
    run.add_argument("--duration", type=float, default=_DEFAULTS.duration_s, metavar="S",
                     help="simulated time in seconds (default: %(default)s)")
    run.add_argument("--friction", type=_friction, action="append", default=[],
                     metavar="JOINT=FACTOR",
                     help="multiply the BAM friction terms of a joint; may be repeated")
    run.add_argument("--extra-mass-g", type=float, default=0.0, metavar="G",
                     help="point mass added at the trunk centre of mass, in grams")
    run.add_argument("--vin", type=float, default=_DEFAULTS.vin, metavar="V",
                     help="supply voltage (default: %(default)s)")
    run.add_argument("--vin-drop-gain", type=float, default=_DEFAULTS.vin_drop_gain,
                     help="voltage sag in V per Nm of summed motor torque (default: %(default)s)")
    run.add_argument("--mean-from", type=float, default=2.0, metavar="S",
                     help="start of the averaging window in seconds (default: %(default)s)")
    run.add_argument("--out", metavar="FILE", help="write the run as a compressed .npz file")
    live = commands.add_parser(
        "live", help="run the live simulation server for the web page and the console"
    )
    live.add_argument("--port", type=int, default=8770, help="port (default: %(default)s)")
    live.add_argument("--host", default="127.0.0.1", help="address to listen on (default: %(default)s)")
    live.add_argument("--mode", choices=["policy", "gantry_hold", "gantry_squat"], default="policy",
                      help="what drives the joints at start (default: %(default)s)")
    live.add_argument("--open", action="store_true", help="open the page in the default browser")
    console = commands.add_parser("console", help="open the desktop monitoring console")
    console.add_argument("--operator-view", action="store_true",
                         help="hide what only the simulation has (speed, faults) and run at real time")
    console.add_argument("--screenshot", metavar="PNG",
                         help="save the window to PNG after --screenshot-after seconds and quit")
    console.add_argument("--screenshot-after", type=float, default=6.0, metavar="S",
                         help="wall seconds before the screenshot (default: %(default)s)")
    console.add_argument("--record", metavar="DIR",
                         help="save frames of the window to DIR (frame_00000.png, ...) after "
                              "--screenshot-after seconds, for --record-seconds, then quit")
    console.add_argument("--record-fps", type=float, default=15.0, metavar="FPS",
                         help="frames per second of --record (default: %(default)s)")
    console.add_argument("--record-seconds", type=float, default=20.0, metavar="S",
                         help="length of --record (default: %(default)s)")
    console.add_argument("--record-size", metavar="WxH",
                         help="window size in pixels instead of maximized (default with --record: 1920x1080)")
    console.add_argument("--page", choices=("overview", "joints", "events"), default="overview",
                         help="page to open on (default: %(default)s)")
    from .live.params import SEQUENCES

    console.add_argument("--sequence", choices=tuple(SEQUENCES),
                         help="start this test sequence once the console is up")
    console.add_argument("--port", type=int, default=8770,
                         help="port of the live server; started here when none runs (default: %(default)s)")
    args = parser.parse_args(argv)
    if args.command != "run":
        return args
    # refused here, before the run, so that a finished run is never thrown away
    if not args.mean_from < args.duration:
        run.error(f"--mean-from ({args.mean_from:g} s) must be before the end of the run "
                  f"(--duration {args.duration:g} s)")
    if args.policy and args.squat:
        run.error("--squat is the open-loop squat on the gantry; it cannot run with --policy")
    if not args.policy and any(v is not None for v in (args.vx, args.vy, args.wz)):
        run.error("--vx, --vy and --wz are commands for a policy: add --policy")
    return args


def scenario_from_args(args: argparse.Namespace) -> sr.Scenario:
    policy = bool(args.policy)
    return sr.Scenario(
        name=args.name or ("squat" if args.squat else "policy" if policy else "standing"),
        duration_s=args.duration,
        squat=args.squat,
        friction_scale=dict(args.friction),
        trunk_extra_mass_kg=args.extra_mass_g / 1000.0,
        vin=args.vin,
        vin_drop_gain=args.vin_drop_gain,
        policy=args.policy,
        command=tuple(float(v or 0.0) for v in (args.vx, args.vy, args.wz)),
        command_delay=policy if args.command_delay is None else args.command_delay,
        seed=args.seed,
    )


def _run(args: argparse.Namespace) -> int:
    scenario = scenario_from_args(args)
    result = sr.run(scenario)
    heat = sr.mean_heat(result, args.mean_from, scenario.duration_s)
    print(f"{scenario.name}: mean heat from {args.mean_from:g} s to {scenario.duration_s:g} s")
    print(evaluate.markdown_table(
        ["Joint", "Copper [W]", "Friction [W]", "Total [W]"],
        [[name, f"{h['copper_w']:.4f}", f"{h['friction_w']:.4f}", f"{h['total_w']:.4f}"]
         for name, h in heat.items()],
    ))
    if args.out:
        print(f"saved {result.save(args.out)}")
    return 0


def _fetch_policy(args: argparse.Namespace) -> int:
    print(policies.fetch(args.file))
    return 0


def _live(args: argparse.Namespace) -> int:
    from .live import server

    url = f"http://localhost:{args.port}/"
    if server.ours_on(args.port):
        print(f"the live server is already running: open {url}")
        return 0
    from .live.session import LiveSession

    running = server.serve_in_thread(LiveSession({"mode": args.mode}), port=args.port, host=args.host)
    print(f"live simulation at {url}   (Ctrl+C to stop)", flush=True)
    if args.open:
        import webbrowser

        webbrowser.open(url)
    running.wait()
    return 0


def _console(args: argparse.Namespace) -> int:
    from .console.app import main as console_main

    return console_main(args)


def main(argv=None) -> int:
    args = parse_args(argv)
    commands = {"run": _run, "fetch-policy": _fetch_policy, "live": _live, "console": _console}
    return commands[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
