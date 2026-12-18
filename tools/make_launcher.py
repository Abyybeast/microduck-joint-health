"""Make the double-click launchers of the desktop console in the repository root.

    .venv\\Scripts\\python tools\\make_launcher.py

Writes
  Microduck Joint Health.bat               double-click: the console in operator view, no terminal window
  Microduck Joint Health.lnk               Windows shortcut with the app icon (absolute paths: made per machine,
                                           git-ignored, run this script again on another computer)
  src/joint_health/console/app_icon.ico    the icon, drawn from the console's logo (16 to 256 px, git-ignored)

The .bat prefers the repository's .venv\\Scripts\\pythonw.exe, so no terminal stays open; under pythonw the
console logs to runs\\console.log.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICO = ROOT / "src" / "joint_health" / "console" / "app_icon.ico"
BAT = ROOT / "Microduck Joint Health.bat"
LNK = ROOT / "Microduck Joint Health.lnk"
ARGS = "-m joint_health.cli console --operator-view"


def bat_text() -> str:
    lines = [
        "@echo off",
        "rem Microduck Joint Health: the desktop console of the live simulation, operator view.",
        "rem Made by tools/make_launcher.py. Log: runs\\console.log",
        'cd /d "%~dp0"',
        f'if exist ".venv\\Scripts\\pythonw.exe" (start "" ".venv\\Scripts\\pythonw.exe" {ARGS} & exit /b)',
        f'where pythonw >nul 2>nul && (start "" pythonw {ARGS} & exit /b)',
        "rem no pythonw: run with python and keep the window open on an error",
        f"python {ARGS} || pause",
    ]
    return "\r\n".join(lines) + "\r\n"


def make_icon():
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter

    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 - QPixmap needs an application
    from joint_health.console.app import logo_pixmap

    img = QImage(256, 256, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.drawPixmap(0, 0, logo_pixmap(128).scaled(256, 256, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.end()
    png = ICO.with_suffix(".png")
    img.save(str(png))
    from PIL import Image

    Image.open(png).save(ICO, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    png.unlink()


def make_shortcut():
    venv = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    pyw = Path(sys.executable).with_name("pythonw.exe")
    target = venv if venv.exists() else (pyw if pyw.exists() else Path(sys.executable))
    ps = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{LNK}');"
          f"$s.TargetPath = '{target}'; $s.Arguments = '{ARGS}';"
          f"$s.WorkingDirectory = '{ROOT}'; $s.IconLocation = '{ICO},0';"
          f"$s.Description = 'Microduck Joint Health: live console of the simulation'; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def main():
    make_icon()
    BAT.write_bytes(bat_text().encode("ascii"))
    if sys.platform == "win32" and shutil.which("powershell"):
        make_shortcut()
    for f in (ICO, BAT, LNK):
        print(f"{'wrote' if f.exists() else 'missing'} {f.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
