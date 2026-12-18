"""Command line: ``joint-health run`` and ``joint-health fetch-policy``."""

from pathlib import Path

import pytest

from joint_health import cli, policies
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


def test_run_with_a_policy_file_walks_with_the_command_delay_on():
    args = cli.parse_args(["run", "--policy", "my.onnx", "--vx", "0.3", "--wz", "-0.5", "--seed", "2"])

    assert cli.scenario_from_args(args) == sr.Scenario(
        name="policy", policy="my.onnx", command=(0.3, 0.0, -0.5), command_delay=True, seed=2,
    )


def test_run_with_a_bare_policy_flag_uses_the_pinned_velstand():
    scenario = cli.scenario_from_args(cli.parse_args(["run", "--policy"]))

    assert scenario.policy == str(policies.policy_path("velstand.onnx"))


def test_run_with_a_policy_can_leave_the_command_delay_out():
    args = cli.parse_args(["run", "--policy", "my.onnx", "--no-command-delay"])

    assert cli.scenario_from_args(args).command_delay is False


def test_run_refuses_a_policy_and_the_open_loop_squat_together(capsys):
    with pytest.raises(SystemExit):
        cli.parse_args(["run", "--policy", "my.onnx", "--squat"])

    assert "--squat" in capsys.readouterr().err


def test_run_refuses_a_walking_command_without_a_policy(capsys):
    with pytest.raises(SystemExit):
        cli.parse_args(["run", "--vx", "0.3"])

    assert "--policy" in capsys.readouterr().err


def test_fetch_policy_prints_where_the_policy_is(monkeypatch, capsys):
    monkeypatch.setattr(policies, "fetch", lambda file: Path("cache") / file)

    assert cli.main(["fetch-policy"]) == 0

    assert capsys.readouterr().out.strip() == str(Path("cache") / "velstand.onnx")


def test_live_defaults_to_the_local_port_and_the_policy():
    args = cli.parse_args(["live"])
    assert (args.port, args.host, args.mode, args.open) == (8770, "127.0.0.1", "policy", False)


def test_live_refuses_an_unknown_mode(capsys):
    with pytest.raises(SystemExit):
        cli.parse_args(["live", "--mode", "flying"])
    assert "--mode" in capsys.readouterr().err


def test_live_says_where_a_running_server_is_instead_of_starting_a_second_one(monkeypatch, capsys):
    from joint_health.live import server
    monkeypatch.setattr(server, "ours_on", lambda port, timeout=1.0: True)

    assert cli.main(["live"]) == 0

    assert "already running" in capsys.readouterr().out


def test_console_flags():
    args = cli.parse_args(["console", "--operator-view", "--screenshot", "shot.png"])
    assert args.operator_view and args.screenshot == "shot.png" and args.port == 8770
    assert args.screenshot_after == 6.0 and args.page == "overview" and args.sequence is None


def test_console_can_open_a_page_and_start_a_test_sequence():
    args = cli.parse_args(["console", "--page", "joints", "--sequence", "walk", "--screenshot-after", "14"])
    assert args.page == "joints" and args.sequence == "walk" and args.screenshot_after == 14.0
    with pytest.raises(SystemExit):
        cli.parse_args(["console", "--sequence", "dance"])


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
