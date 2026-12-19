"""The guides that make results/ readable on GitHub (scripts/results_index.py)."""

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def _tool():
    spec = importlib.util.spec_from_file_location("results_index", ROOT / "scripts" / "results_index.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # dataclasses look their module up while the class is built
    spec.loader.exec_module(module)
    return module


def test_every_results_folder_gets_a_guide_that_names_each_of_its_files():
    pages = _tool().build(RESULTS)
    for folder in [RESULTS, *(p for p in RESULTS.rglob("*") if p.is_dir())]:
        assert folder / "README.md" in pages, folder
    for f in RESULTS.rglob("*"):
        if f.is_file() and f.name != "README.md":
            assert f"`{f.name}`" in pages[f.parent / "README.md"], f


def test_the_committed_guides_match_the_results():
    for path, text in _tool().build(RESULTS).items():
        assert path.read_text(encoding="utf-8") == text, f"{path} is stale: run scripts/results_index.py"


def test_a_new_results_file_without_a_description_is_refused(tmp_path):
    copy = tmp_path / "results"
    shutil.copytree(RESULTS, copy)
    (copy / "gate1" / "extra.csv").write_text("x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="extra.csv"):
        _tool().build(copy)


def test_the_index_reads_each_verdict_from_its_summary(tmp_path):
    rows = {line.split("|")[1].strip(): line for line in _tool().build(RESULTS)[RESULTS / "README.md"].splitlines()
            if line.startswith("| [")}
    assert "Failed" in rows["[GATE 3](gate3/)"]
    assert "Passed" in rows["[GATE 2](gate2/)"]
    copy = tmp_path / "results"
    shutil.copytree(RESULTS, copy)
    summary = copy / "gate2" / "summary.json"
    summary.write_text(summary.read_text(encoding="utf-8").replace('"passed": true', '"passed": false'),
                       encoding="utf-8")
    rows = {line.split("|")[1].strip(): line for line in _tool().build(copy)[copy / "README.md"].splitlines()
            if line.startswith("| [")}
    assert "Failed" in rows["[GATE 2](gate2/)"]
