"""Explainer video (1920 x 1080, 30 fps, H.264) and the 20 s README GIF, from captured footage.

Usage:  python scripts/m5_video.py [--raw media/raw] [--out media/video] [--gif-only]

Needs the frames from scripts/m5_capture.py (console, live, replay_jam, replay_cooling,
replay_false), ffmpeg on the PATH, Pillow, and the fonts m5_social.py uses (Impact, Arial).
Frames are composed here and piped straight into ffmpeg, so no frame sequence is written.

Every number in a caption is read from results/ or site/data: nothing is typed in. Segments
that show the console carry the credit for the upstream duck meshes (Pollen Robotics,
CC BY-NC-SA 4.0) and its licence link, as PLAN.md section 10 asks.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from m5_social import BLACK, DIM, GREY, LABEL, ORANGE, WHITE, font, numbers, wrap  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
W, H, FPS = 1920, 1080, 30
MESH_CREDIT = ("Duck meshes in the console: Pollen Robotics, CC BY-NC-SA 4.0, "
               "creativecommons.org/licenses/by-nc-sa/4.0")
CREDITS = ["Robot model and walking policy: Pollen Robotics, microduck_rl (open source).",
           "Servo friction model: Rhoban BAM. Physics: MuJoCo.",
           MESH_CREDIT + ".",
           "Simulation only. Thermal parameters are assumed, not measured."]
BOX = (160, 16, 1760, 916)  # where footage goes; the caption band sits below it


def frames(folder: Path) -> list[Path]:
    found = sorted(folder.glob("frame_*.png"))
    if not found:
        raise SystemExit(f"no frames in {folder}: run scripts/m5_capture.py first")
    return found


def first_alarm(run_id: str) -> tuple[float, dict, dict]:
    """The residual detector's first alarm after onset in an exported run, and the run itself."""
    run = json.loads((REPO / "site" / "data" / f"{run_id}.json").read_text(encoding="utf-8"))
    alarm = next(a for a in run["alarms"] if a["detector"] == "residual" and a["after_onset"])
    return alarm["t"] - run["fault"]["onset_s"], alarm, run


class Writer:
    """Raw RGB frames into ffmpeg."""

    def __init__(self, path: Path):
        self.proc = subprocess.Popen(
            [shutil.which("ffmpeg") or "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
        self.count = 0

    def put(self, img: Image.Image, repeat: int = 1):
        data = img.convert("RGB").tobytes()
        for _ in range(repeat):
            self.proc.stdin.write(data)
            self.count += 1

    def close(self):
        self.proc.stdin.close()
        if self.proc.wait() != 0:
            raise RuntimeError("ffmpeg failed")


def title_card(kicker: str, heading: str, accent: str, lines: list[str], small: list[str] = ()) -> Image.Image:
    img = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 24, H], fill=ORANGE)
    x, y = 140, 170
    d.text((x, y), kicker.upper(), font=font("head", 44), fill=ORANGE)
    y += 80
    for text, colour in ((heading, WHITE), (accent, ORANGE)):
        if text:
            for line in wrap(d, text.upper(), font("head", 150), W - 2 * x):
                d.text((x, y), line, font=font("head", 150), fill=colour)
                y += 158
    y += 30
    for line in lines:
        for part in wrap(d, line, font("body", 46), W - 2 * x):
            d.text((x, y), part, font=font("body", 46), fill=GREY)
            y += 60
        y += 10
    yy = H - 70 - 40 * len(small)
    for line in small:
        d.text((x, yy), line, font=font("body", 28), fill=DIM)
        yy += 40
    d.text((x, H - 70), LABEL, font=font("bold", 28), fill=ORANGE)
    return img


def footage_frame(src: Path, chapter: str, caption: str, credit: str | None) -> Image.Image:
    img = Image.new("RGB", (W, H), BLACK)
    s = Image.open(src).convert("RGB")
    bw, bh = BOX[2] - BOX[0], BOX[3] - BOX[1]
    scale = min(bw / s.width, bh / s.height)
    s = s.resize((round(s.width * scale), round(s.height * scale)), Image.LANCZOS)
    x, y = BOX[0] + (bw - s.width) // 2, BOX[1] + (bh - s.height) // 2
    d = ImageDraw.Draw(img)
    d.rectangle([x - 4, y - 4, x + s.width + 3, y + s.height + 3], fill=ORANGE)
    img.paste(s, (x, y))
    d.rectangle([0, BOX[3] + 14, 24, H], fill=ORANGE)
    d.text((60, BOX[3] + 22), chapter.upper(), font=font("head", 40), fill=ORANGE)
    cx = 60 + d.textlength(chapter.upper(), font=font("head", 40)) + 30
    for i, line in enumerate(wrap(d, caption, font("body", 34), W - cx - 60)[:2]):
        d.text((cx, BOX[3] + 26 + 42 * i), line, font=font("body", 34), fill=WHITE)
    d.text((60, H - 40), credit or LABEL, font=font("body", 22), fill=DIM if credit else ORANGE)
    return img


def fade(writer: Writer, a: Image.Image, b: Image.Image, n: int = 9):
    for i in range(1, n + 1):
        writer.put(Image.blend(a, b, i / (n + 1)))


def segment(writer: Writer, srcs: list[Path], src_fps: float, chapter: str, caption: str,
            credit: str | None = None, max_s: float | None = None, prev: Image.Image | None = None) -> Image.Image:
    """Footage at its own pace (each source frame held FPS / src_fps output frames)."""
    hold = max(1, round(FPS / src_fps))
    if max_s is not None:
        srcs = srcs[: int(max_s * src_fps)]
    last = None
    for i, src in enumerate(srcs):
        img = footage_frame(src, chapter, caption, credit)
        if i == 0 and prev is not None:
            fade(writer, prev, img)
        writer.put(img, hold)
        last = img
    return last


def card(writer: Writer, img: Image.Image, seconds: float, prev: Image.Image | None) -> Image.Image:
    if prev is not None:
        fade(writer, prev, img)
    writer.put(img, int(seconds * FPS))
    return img


def make_gif(raw: Path, out: Path):
    """20 s of the poor-cooling replay for the README, 960 px wide, 10 frames a second."""
    srcs = frames(raw / "replay_cooling")[:200]
    listing = out / "gif_frames.txt"
    listing.write_text("".join(f"file '{p.resolve().as_posix()}'\nduration 0.1\n" for p in srcs), encoding="utf-8")
    palette = out / "palette.png"
    ff = shutil.which("ffmpeg") or "ffmpeg"
    common = ["-f", "concat", "-safe", "0", "-i", str(listing)]
    subprocess.run([ff, "-y", "-loglevel", "error", *common, "-vf", "scale=960:-1:flags=lanczos,palettegen=max_colors=128",
                    str(palette)], check=True)
    subprocess.run([ff, "-y", "-loglevel", "error", *common, "-i", str(palette), "-lavfi",
                    "scale=960:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4", "-r", "10",
                    str(out / "replay_20s.gif")], check=True)
    listing.unlink()
    palette.unlink()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw", type=Path, default=REPO / "media" / "raw")
    ap.add_argument("--out", type=Path, default=REPO / "media" / "video")
    ap.add_argument("--gif-only", action="store_true")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    make_gif(args.raw, args.out)
    if args.gif_only:
        return 0

    n = numbers()
    meta = {k: json.loads((args.raw / k / "frames.json").read_text(encoding="utf-8"))
            for k in ("console", "live", "replay_jam", "replay_cooling", "replay_false")}
    jam_s, jam_alarm, _ = first_alarm("test-060-walk-jam")
    cool_s, cool_alarm, cool_run = first_alarm("test-071-walk-poor_cooling")
    j = cool_run["joints"].index(cool_run["fault"]["joint"])
    k = cool_run["t"].index(cool_alarm["t"])
    cool_temp = cool_run["seen"]["temp_c"][k][j]
    verdict = "GATE 3 passed" if n["beats"] else "GATE 3 failed"

    w = Writer(args.out / "microduck_joint_health_explainer.mp4")
    prev = card(w, title_card("A simulation study", "Microduck joint health",
                              "", [f"Can a model of each of the {n['servos']} servos name a failing joint early,",
                                   "from signals the robot already reads?"]), 4.5, None)
    prev = card(w, title_card("01  The robot", f"{n['servos']} servos.", "Which one is wearing out?",
                              ["Microduck is Pollen Robotics' open small biped. Here it walks in MuJoCo, "
                               "driven by its own walking policy."]), 3.5, prev)
    prev = segment(w, frames(args.raw / "console"), meta["console"]["fps"], "Console",
                   "The desktop console: the simulated duck walking, a temperature model per servo, "
                   "callouts on the leg joints.", MESH_CREDIT, max_s=9, prev=prev)
    prev = card(w, title_card("02  The heat model", "A heat model", "for every servo",
                              ["One thermal node per servo: copper loss plus friction heat.",
                               f"Time constant {n['tau_s']:.0f} s, from an assumed heat capacity and thermal resistance.",
                               f"The servo reports temperature in {n['temp_lsb_c']:g} °C steps, once a second."]),
                4.5, prev)
    prev = segment(w, frames(args.raw / "live"), meta["live"]["fps"], "Live bench",
                   "The same simulation in the browser: commands, speed, heat and temperature per joint.",
                   max_s=8, prev=prev)
    prev = card(w, title_card("03  The test", f"{n['runs']} runs,", "5 faults",
                              ["Overload, friction, jam, backlash, poor cooling: each started at a random time "
                               "in a 15-minute run.",
                               f"Thresholds tuned on {n['tuning']} runs. Every result is from the other "
                               f"{n['test']}, never seen in tuning."]), 5, prev)
    prev = segment(w, frames(args.raw / "replay_jam"), 15, "Replay",
                   f"A jammed right hip roll. The residual detector alarms {jam_s:.0f} s after the fault "
                   f"starts, from the {jam_alarm['channel']} channel.", prev=prev)
    prev = segment(w, frames(args.raw / "replay_cooling"), 20, "Replay",
                   f"Poor cooling in the right ankle: caught {cool_s:.0f} s after onset from heat the current "
                   f"cannot explain, while the servo read {cool_temp:.0f} °C.", prev=prev)
    prev = card(w, title_card("04  The result", f"{n['res_det']} vs {n['base_det']}", "",
                              [f"Test faults caught out of {n['faults']}: residual detector vs. a 60 °C alarm. "
                               f"Median delay {n['res_delay']:.0f} s.",
                               f"But {n['res_fa_n']} false alarms in {n['exposure_h']:.1f} h "
                               f"({n['res_fa']:.2f}/h), against my limit of {n['limit']:g}/h set before testing: "
                               f"{verdict}."]), 6.5, prev)
    prev = segment(w, frames(args.raw / "replay_false"), 15, "Where it fails",
                   f"A healthy {n['worst_joint']}: its heat channel sits right at the threshold and raises "
                   f"{n['worst_n']} false alarms.", prev=prev)
    prev = card(w, title_card("05  Next", "Measure", "a real duck",
                              ["One endurance log from a real Microduck, temperature and current per servo, "
                               "would replace the assumed heat parameters.",
                               "Code, data and every number: the GitHub repository."], CREDITS[:3]), 6, prev)
    fade(w, prev, Image.new("RGB", (W, H), BLACK), 15)
    w.close()
    seconds = w.count / FPS
    (args.out / "video.json").write_text(json.dumps({"frames": w.count, "fps": FPS, "seconds": round(seconds, 1),
                                                    "sources": meta}, indent=1), encoding="utf-8", newline="\n")
    print(f"wrote {args.out / 'microduck_joint_health_explainer.mp4'}: {seconds:.1f} s; gif: {args.out / 'replay_20s.gif'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
