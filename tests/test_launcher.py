"""The double-click launcher of the console (tools/make_launcher.py)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _tool():
    spec = importlib.util.spec_from_file_location("make_launcher", ROOT / "tools" / "make_launcher.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_batch_file_opens_the_operator_view_from_the_repository_venv():
    text = _tool().bat_text()
    assert "\r\n" in text and "\n" not in text.replace("\r\n", "")      # CRLF only
    assert 'cd /d "%~dp0"' in text
    assert r".venv\Scripts\pythonw.exe" in text
    assert text.count("joint_health.cli console --operator-view") == 3  # venv, pythonw on PATH, python fallback
    assert "|| pause" in text


def test_the_batch_file_holds_no_machine_path():
    text = _tool().bat_text()
    assert ":\\" not in text and str(ROOT) not in text


def test_the_shortcut_is_per_machine_and_ignored_by_git():
    tool = _tool()
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert tool.LNK.name in ignore and tool.ICO.relative_to(ROOT).as_posix() in ignore
