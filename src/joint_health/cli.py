"""Command line entry point: ``joint-health``.

Only ``run`` exists so far. ``inject``, ``evaluate`` and ``export`` come with
the later milestones of PLAN.md.
"""

from __future__ import annotations

import argparse

from . import evaluate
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
    run = commands.add_parser("run", help="simulate one headless run on the virtual gantry")
    run.add_argument("--name", help="scenario name (default: standing or squat)")
    run.add_argument("--squat", action="store_true", help="1 Hz open-loop squat instead of standing")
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
    args = parser.parse_args(argv)
    if args.command == "run" and not args.mean_from < args.duration:
        # refused here, before the run, so that a finished run is never thrown away
        run.error(f"--mean-from ({args.mean_from:g} s) must be before the end of the run "
                  f"(--duration {args.duration:g} s)")
    return args


def scenario_from_args(args: argparse.Namespace) -> sr.Scenario:
    return sr.Scenario(
        name=args.name or ("squat" if args.squat else "standing"),
        duration_s=args.duration,
        squat=args.squat,
        friction_scale=dict(args.friction),
        trunk_extra_mass_kg=args.extra_mass_g / 1000.0,
        vin=args.vin,
        vin_drop_gain=args.vin_drop_gain,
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


def main(argv=None) -> int:
    args = parse_args(argv)
    return {"run": _run}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
