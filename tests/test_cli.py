"""Command line: ``joint-health run``."""

import pytest

from joint_health import cli
from joint_health import sim_runner as sr


def test_run_defaults_to_the_probe_settings():
    scenario = cli.scenario_from_args(cli.parse_args(["run"]))

    assert scenario == sr.Scenario(name="standing")


def test_run_squat_with_a_worn_knee_and_extra_mass():
    args = cli.parse_args(
        ["run", "--squat", "--friction", "left_knee=3", "--extra-mass-g", "200",
         "--duration", "5", "--name", "worn"]
    )

    assert cli.scenario_from_args(args) == sr.Scenario(
        name="worn", duration_s=5.0, squat=True,
        friction_scale={"left_knee": 3.0}, trunk_extra_mass_kg=0.2,
    )


def test_run_names_a_squat_after_what_it_does_when_no_name_is_given():
    assert cli.scenario_from_args(cli.parse_args(["run", "--squat"])).name == "squat"


def test_run_accepts_several_worn_joints():
    args = cli.parse_args(["run", "--friction", "left_knee=2", "--friction", "right_ankle=1.5"])

    assert cli.scenario_from_args(args).friction_scale == {"left_knee": 2.0, "right_ankle": 1.5}


def test_run_rejects_a_friction_argument_without_a_factor(capsys):
    with pytest.raises(SystemExit):
        cli.parse_args(["run", "--friction", "left_knee"])

    assert "JOINT=FACTOR" in capsys.readouterr().err


def test_run_refuses_an_averaging_window_that_starts_after_the_run_ends(monkeypatch, capsys):
    def never(scenario):
        raise AssertionError("the run must not start")

    monkeypatch.setattr(sr, "run", never)

    with pytest.raises(SystemExit):
        cli.main(["run", "--duration", "1"])  # --mean-from defaults to 2 s

    assert "--mean-from" in capsys.readouterr().err


@pytest.mark.sim
def test_run_writes_the_run_file_and_prints_the_knee_heat(tmp_path, capsys):
    pytest.importorskip("mujoco")
    pytest.importorskip("bam")
    try:
        sr.upstream_dir()
    except FileNotFoundError as error:
        pytest.skip(str(error))
    out = tmp_path / "short.npz"

    code = cli.main(["run", "--squat", "--duration", "0.5", "--mean-from", "0.1", "--out", str(out)])

    assert code == 0
    assert sr.RunResult.load(out).scenario.squat
    printed = capsys.readouterr().out
    assert "left_knee" in printed and "right_knee" in printed
