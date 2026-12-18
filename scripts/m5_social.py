"""LinkedIn cards: landscape 2400 x 1256 (1200 x 627 at 2x), a screenshot in the middle and what it
shows on the right, in orange, white and black.

Usage:  python scripts/m5_social.py [--out media/social] [--console PNG] [--live PNG]
                                    [--replay PNG] [--results PNG] [--limits PNG]

Every number on a card is read here from a results file of this repository: results/gate2,
results/m3 and results/gate3 (summary.json), data/m3_split.json. Nothing is typed in by hand.
Screenshots default to frames captured by scripts/m5_capture.py under media/raw.

Headings use a heavy condensed face like the Microduck title (Impact, installed with Windows
and macOS); body text uses Arial. Cards that show the console carry the credit for the
upstream duck meshes (Pollen Robotics, CC BY-NC-SA 4.0), as PLAN.md section 10 asks.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO = Path(__file__).resolve().parents[1]
RAW = REPO / "media" / "raw"
W, H = 2400, 1256
BLACK, INK, WHITE, GREY, DIM = (12, 12, 12), (24, 24, 24), (255, 255, 255), (196, 196, 196), (138, 138, 138)
ORANGE = (255, 106, 0)
LABEL = "Simulation. Thermal parameters are assumed, not measured."
MESH_CREDIT = "Duck meshes in the console: Pollen Robotics, CC BY-NC-SA 4.0 (creativecommons.org/licenses/by-nc-sa/4.0)"

FONT_DIRS = [Path("C:/Windows/Fonts"), Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"),
             Path("/usr/share/fonts/truetype/msttcorefonts")]
FONT_FILES = {"head": ["impact.ttf", "Impact.ttf"], "body": ["arial.ttf", "Arial.ttf"],
              "bold": ["arialbd.ttf", "Arial Bold.ttf"]}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    for d in FONT_DIRS:
        for name in FONT_FILES[kind]:
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    raise FileNotFoundError(f"no {kind} font ({FONT_FILES[kind]}) in {FONT_DIRS}")


def wrap(draw, text, f, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=f) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def latest_frame(folder: Path, which: str = "last") -> Path | None:
    frames = sorted(folder.glob("frame_*.png"))
    if not frames:
        return None
    return frames[-1] if which == "last" else frames[len(frames) // 2]


def numbers() -> dict:
    """Every figure the cards quote, from the results files."""
    g2 = json.loads((REPO / "results/gate2/summary.json").read_text(encoding="utf-8"))
    g3_path = REPO / "results/gate3/summary.json"
    if not g3_path.exists():
        raise SystemExit("results/gate3/summary.json is missing: run scripts/gate3_evaluate.py first")
    g3 = json.loads(g3_path.read_text(encoding="utf-8"))
    inv = json.loads((REPO / "results/gate3/investigation.json").read_text(encoding="utf-8"))
    split = json.loads((REPO / "data/m3_split.json").read_text(encoding="utf-8"))
    runs = split["runs"] if isinstance(split, dict) else split
    n_tuning = sum(1 for r in runs if r["split"] == "tuning")
    n_test = sum(1 for r in runs if r["split"] == "test")
    hours = sum(r["duration_s"] for r in runs) / 3600.0
    s = g3["summary"]
    res, base, sym = s["residual"], s["baseline"], s["symmetry"]
    worst = inv["pairs"][0]
    from joint_health import dataset, sensors  # noqa: PLC0415 (only the cards need the package)
    return {"tau_s": g2["time_constant_s"], "runs": len(runs), "tuning": n_tuning, "test": n_test, "hours": hours,
            "servos": len(dataset.SERVO_JOINTS), "temp_lsb_c": sensors.SensorModel().temperature_lsb_c,
            "faults": res["faults"], "res_det": res["detected"], "base_det": base["detected"], "sym_det": sym["detected"],
            "res_fa": res["false_alarms_per_hour"], "base_fa": base["false_alarms_per_hour"],
            "res_fa_n": res["false_alarms"], "exposure_h": res["exposure_h"],
            "limit": g3["criterion"]["limit_per_hour"], "beats": g3["criterion"]["residual_beats_baseline"],
            "res_delay": res["median_delay_s"], "res_joint": res["joint_accuracy"], "res_kind": res["kind_accuracy"],
            "worst_n": worst["alarms"], "worst_joint": worst["joint"].replace("_", " "), "falls": len(g3["falls"])}


def card(number: int, total: int, heading: str, accent: str, body: list[str], stat: str, stat_caption: str,
         shot: Path | None, shot_caption: str, credit: str | None = None) -> Image.Image:
    img = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(img)
    # left band: card number and the project name, turned on its side
    d.rectangle([0, 0, 250, H], fill=INK)
    d.text((40, 40), f"{number:02d}", font=font("head", 150), fill=ORANGE)
    d.text((44, 210), f"/ {total:02d}", font=font("head", 48), fill=DIM)
    name, room = "MICRODUCK JOINT HEALTH", H - 330 - 60  # the band below the number, turned on its side
    size = 92
    while d.textlength(name, font=font("head", size)) > room:
        size -= 2
    left, top, right, bottom = d.textbbox((0, 0), name, font=font("head", size))
    side = Image.new("RGBA", (right + 4, bottom + 4), (0, 0, 0, 0))
    ImageDraw.Draw(side).text((0, 0), name, font=font("head", size), fill=WHITE)
    side = side.rotate(90, expand=True)
    img.paste(side, (125 - side.width // 2, H - 60 - side.height), side)

    # middle: the screenshot, framed in orange
    box = (310, 96, 1590, H - 150)
    if shot is not None and shot.exists():
        s = Image.open(shot).convert("RGB")
        scale = min((box[2] - box[0]) / s.width, (box[3] - box[1]) / s.height)
        s = s.resize((round(s.width * scale), round(s.height * scale)), Image.LANCZOS)
        x = box[0] + (box[2] - box[0] - s.width) // 2
        y = box[1] + (box[3] - box[1] - s.height) // 2
        glow = Image.new("RGBA", (s.width + 80, s.height + 80), (0, 0, 0, 0))
        ImageDraw.Draw(glow).rectangle([40, 40, s.width + 40, s.height + 40], fill=(255, 106, 0, 90))
        glow = glow.filter(ImageFilter.GaussianBlur(24))
        img.paste(glow, (x - 40, y - 40), glow)
        d.rectangle([x - 6, y - 6, x + s.width + 5, y + s.height + 5], fill=ORANGE)
        img.paste(s, (x, y))
        d.text((x, y + s.height + 22), shot_caption, font=font("body", 30), fill=GREY)
    else:
        d.rectangle(box, outline=DIM, width=3)
        d.text((box[0] + 30, box[1] + 30), f"missing screenshot: {shot}", font=font("body", 32), fill=DIM)

    # right: heading, body, one number
    x0, width = 1660, 680
    y = 96
    head = font("head", 104)
    for line in wrap(d, heading.upper(), head, width):
        d.text((x0, y), line, font=head, fill=WHITE)
        y += 112
    if accent:
        for line in wrap(d, accent.upper(), head, width):
            d.text((x0, y), line, font=head, fill=ORANGE)
            y += 112
    y += 18
    d.rectangle([x0, y, x0 + 140, y + 10], fill=ORANGE)
    y += 44
    bf = font("body", 36)
    for para in body:
        for line in wrap(d, para, bf, width):
            d.text((x0, y), line, font=bf, fill=GREY)
            y += 50
        y += 18
    y = max(y + 10, H - 420)
    d.text((x0, y), stat, font=font("head", 150), fill=ORANGE)
    y += 170
    for line in wrap(d, stat_caption, font("bold", 32), width):
        d.text((x0, y), line, font=font("bold", 32), fill=WHITE)
        y += 42

    # bottom: the label every page of this project carries, and the mesh credit where it applies
    d.text((310, H - 92), LABEL, font=font("bold", 28), fill=ORANGE)
    if credit:
        d.text((310, H - 52), credit, font=font("body", 24), fill=DIM)
    return img


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=REPO / "media" / "social")
    ap.add_argument("--console", type=Path, default=latest_frame(RAW / "console"))
    ap.add_argument("--live", type=Path, default=latest_frame(RAW / "live"))
    ap.add_argument("--replay", type=Path, default=latest_frame(RAW / "replay_jam"))
    ap.add_argument("--results", type=Path, default=REPO / "results" / "gate3" / "gate3.png")
    ap.add_argument("--limits", type=Path, default=latest_frame(RAW / "replay_false"))
    args = ap.parse_args(argv)
    n = numbers()
    pct = lambda a, b: f"{100 * a / b:.0f} %" if b else "–"  # noqa: E731
    verdict = "GATE 3 passed." if n["beats"] else "GATE 3 failed."
    total = 5
    cards = [
        card(1, total, f"{n['servos']} servos.", "Which one is wearing out?",
             [f"Microduck walks on {n['servos']} Dynamixel XL330 servos. A worn, jammed or overloaded joint "
              "changes its current and its motion before it gets hot.",
              "This project asks, in simulation: can a model of each servo name that joint early, from "
              "signals the robot already reads?"],
             f"{n['temp_lsb_c']:g} °C", "the temperature step each servo reports, once a second "
             "(XL330 datasheet)",
             args.console, "Desktop console: the simulated duck walking, a temperature callout per leg joint",
             MESH_CREDIT),
        card(2, total, "A heat model", "for every servo",
             ["The open Microduck model walks in MuJoCo with Rhoban's BAM friction model. Each servo gets one "
              "thermal node: copper loss plus friction heat.",
              "The detectors read the signals the way the XL330 reports them, not the true state."],
             f"{n['tau_s']:.0f} s", "thermal time constant per servo, from an assumed heat capacity and "
             "thermal resistance", args.live, "Live web bench: the simulated duck walking, with the plots it reads"),
        card(3, total, f"{n['runs']} runs,", "5 faults",
             ["Overload, friction, jam, backlash and poor cooling, each started at a random time in a 15-minute run.",
              f"Thresholds were tuned on {n['tuning']} runs. Every result comes from the other {n['test']}, "
              "which the tuning never saw."],
             f"{n['hours']:.1f} h", "of simulated standing, walking, turning and squatting",
             args.replay, "Replay page: a jammed hip, its residual levels and the alarm log"),
        card(4, total, "Model vs.", "thermometer",
             [f"On {n['test']} test runs the model-based detector caught {n['res_det']} of {n['faults']} faults, "
              f"median {n['res_delay']:.0f} s after onset. A 60 °C alarm caught {n['base_det']}.",
              f"But it raised {n['res_fa_n']} false alarms in {n['exposure_h']:.1f} h ({n['res_fa']:.2f}/h). "
              f"My limit, set before testing, was {n['limit']:g}/h. {verdict}"],
             f"{n['res_det']} vs {n['base_det']}", f"test faults caught out of {n['faults']}: residual detector "
             "vs. a 60 °C alarm", args.results,
             f"GATE 3 on {n['test']} test runs: detection, delay, false alarms, time to 70 °C"),
        card(5, total, "Where it", "falls short",
             [f"{n['worst_n']} of the {n['res_fa_n']} false alarms came from one healthy {n['worst_joint']} whose "
              "heat channel sat right at its threshold.",
              f"It names the fault type right {pct(n['res_kind'] or 0, 1)} of the time. Next: an endurance log "
              "from a real Microduck, to replace the assumed heat parameters."],
             f"{n['res_fa']:.2f}/h", f"false alarms per hour, against a limit of {n['limit']:g}/h",
             args.limits, f"Replay page: the healthy {n['worst_joint']} behind {n['worst_n']} false alarms"),
    ]
    args.out.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate(cards, 1):
        c.save(args.out / f"card_{i:02d}.png", optimize=True)
    cards[0].save(args.out / "carousel.pdf", save_all=True, append_images=cards[1:], resolution=200)
    print(f"wrote {len(cards)} cards and carousel.pdf to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
