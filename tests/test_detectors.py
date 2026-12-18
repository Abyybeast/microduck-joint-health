"""The three detectors on synthetic windows whose answer is known."""

import math

import numpy as np
import pytest

from joint_health import dataset, detectors, sensors, thermal

J = len(dataset.SERVO_JOINTS)
KNEE = dataset.SERVO_JOINTS.index("left_knee")
RKNEE = dataset.SERVO_JOINTS.index("right_knee")
LEGS = [i for i, n in enumerate(dataset.SERVO_JOINTS) if n.startswith(("left_", "right_"))]


def features(seconds=600, scenario="walk", temp=None, current=None, track=None, travel=None,
             speed=None, vin=7.4, temp0=25.0):
    n = seconds

    def fill(value, default):
        if value is None:
            return np.full((n, J), default, dtype=float)
        value = np.asarray(value, dtype=float)
        return np.broadcast_to(value, (n, J)).copy()

    current = fill(current, 0.05)
    return detectors.Features(
        scenario=scenario, joint_names=dataset.SERVO_JOINTS, t=np.arange(1, n + 1, dtype=float),
        current_a=current, heat_proxy_w=current * vin, track_rms_rad=fill(track, 0.1),
        speed_rms_radps=fill(speed, 1.0), travel_rad=fill(travel, 0.3), temp_c=fill(temp, temp0),
        vin_v=np.full(n, vin), temp0_c=np.full(J, temp0),
    )


# ---------------------------------------------------------------- features


def test_window_features_are_one_second_windows_of_the_bus_signals():
    t = np.arange(100) * 0.02
    q = np.tile(np.linspace(0, 1, 100)[:, None], (1, J))
    obs = sensors.Observed(
        run_id="r", scenario="walk", joint_names=dataset.SERVO_JOINTS, t=t, q=q, dq=np.full((100, J), 2.0),
        q_target=q + 0.1, current_a=np.full((100, J), 0.2), t_slow=np.array([0.0, 1.0, 2.0]),
        temp_c=np.array([[25.0] * J, [26.0] * J, [27.0] * J]), vin_v=np.array([7.4, 7.3, 7.2]),
    )
    f = detectors.window_features(obs)
    np.testing.assert_array_equal(f.t, [1.0, 2.0])
    np.testing.assert_allclose(f.current_a, 0.2)
    np.testing.assert_allclose(f.heat_proxy_w[:, 0], [0.2 * 7.3, 0.2 * 7.2])
    np.testing.assert_allclose(f.track_rms_rad, 0.1)
    np.testing.assert_allclose(f.speed_rms_radps, 2.0)
    np.testing.assert_allclose(f.travel_rad[0, 0], q[49, 0] - q[0, 0])
    np.testing.assert_array_equal(f.temp_c[:, 0], [26.0, 27.0])
    np.testing.assert_array_equal(f.temp0_c, 25.0)


def test_score_is_100_when_quiet_and_50_at_the_alarm_level():
    np.testing.assert_allclose(detectors.score_from_level(np.array([0.0, 1.0, 2.0, -1.0])),
                               [100.0, 50.0, 25.0, 100.0])


# ---------------------------------------------------------------- baseline


def test_baseline_alarms_at_60_degc_on_that_servo_only():
    temp = np.full((600, J), 40.0)
    temp[300:, KNEE] = 60.0
    out = detectors.BaselineDetector().run(features(temp=temp))
    assert not out.alarm[:300].any()
    assert out.alarm[300:, KNEE].all()
    assert out.alarm[:, [i for i in range(J) if i != KNEE]].sum() == 0
    assert out.likely_fault[400, KNEE] == "overheating"
    assert out.fault_joint[400] == "left_knee"
    assert out.score[400, KNEE] <= 50.0


def test_baseline_time_to_limit_is_a_straight_line_through_the_last_two_minutes():
    temp = 30.0 + 0.05 * np.arange(1, 601)[:, None] * np.ones(J)  # 3 K per minute
    out = detectors.BaselineDetector().run(features(temp=temp))
    k = 400
    assert out.time_to_limit_s[k, 0] == pytest.approx((70.0 - temp[k, 0]) / 0.05, rel=1e-6)
    cooling = detectors.BaselineDetector().run(features(temp=temp[::-1].copy()))
    assert math.isinf(cooling.time_to_limit_s[k, 0])


def test_the_warm_up_covers_the_two_minutes_a_standing_duck_takes_to_settle():
    # tuning split: after getting up, a healthy standing duck's knee current and tracking error
    # settle over about 120 s; fault onsets start at 120 s
    assert detectors.WARMUP_S == 120.0
    assert detectors.FIT_FROM_S >= detectors.WARMUP_S
    assert detectors.WARMUP_S <= dataset.ONSET_RANGE_S[0]


def test_no_alarm_during_the_warm_up():
    out = detectors.BaselineDetector().run(features(temp=65.0))
    assert not out.alarm[: int(detectors.WARMUP_S) - 1].any()
    assert out.alarm[int(detectors.WARMUP_S):].all()


# ---------------------------------------------------------------- calibration shared by the other two


def healthy_calibration(scenario="walk", **thresholds):
    base = features(scenario=scenario)
    cal = detectors.Calibration.default()
    cal.baselines[scenario] = {
        "current_a": {"mean": [0.05] * J, "std": [0.005] * J},
        "track_rms_rad": {"mean": [0.1] * J, "std": [0.01] * J},
        "travel_rad": {"mean": [0.3] * J, "std": [0.03] * J},
        "speed_rms_radps": {"mean": [1.0] * J, "std": [0.1] * J},
        "heat_unexplained_w": {"mean": [0.0] * J, "std": [0.025] * J},
    }
    cal.heat_factor[scenario] = [1.0] * J
    cal.symmetry[scenario] = {
        "heat": {"mean": [0.0] * 5, "std": [0.05] * 5},
        "track": {"mean": [0.0] * 5, "std": [0.05] * 5},
    }
    cal.thresholds.update(thresholds)
    return base, cal


# ---------------------------------------------------------------- symmetry


def test_symmetry_finds_the_side_whose_heat_changed():
    _, cal = healthy_calibration()
    current = np.full((600, J), 0.05)
    current[300:, KNEE] = 0.08  # left knee heat x1.6
    out = detectors.SymmetryDetector(cal).run(features(current=current))
    assert not out.alarm[:299].any()
    first = np.flatnonzero(out.alarm.any(axis=1))[0]
    assert 300 <= first < 340
    assert out.alarm[first, KNEE] and not out.alarm[first, RKNEE]
    assert out.fault_joint[first] == "left_knee"
    assert "heat_log_ratio_z" in out.signals


def test_symmetry_is_off_in_turns_and_while_standing():
    for scenario in ("turn_left", "turn_right", "stand"):
        _, cal = healthy_calibration(scenario)
        current = np.full((600, J), 0.05)
        current[300:, KNEE] = 0.2
        out = detectors.SymmetryDetector(cal).run(features(scenario=scenario, current=current))
        assert not out.alarm.any()
        assert (out.score == 100.0).all()
        assert out.likely_fault[400, KNEE] == ""


def test_symmetry_misses_a_load_that_both_legs_share():
    _, cal = healthy_calibration()
    current = np.full((600, J), 0.05)
    current[300:, LEGS] = 0.09
    assert not detectors.SymmetryDetector(cal).run(features(current=current)).alarm.any()


# ---------------------------------------------------------------- residual


def test_residual_is_quiet_on_the_healthy_baseline():
    base, cal = healthy_calibration()
    heat = base.heat_proxy_w
    temps = thermal.simulate(heat, 1.0, thermal.ThermalParams(ambient_c=25.0))
    base.temp_c = np.floor(temps[1:] + 0.5)
    out = detectors.ResidualDetector(cal).run(base)
    assert not out.alarm.any()
    assert (out.score > 50).all()


def test_residual_alarms_on_a_current_rise_and_calls_it_on_that_joint():
    base, cal = healthy_calibration()
    current = np.full((600, J), 0.05)
    current[300:, KNEE] = 0.08
    f = features(current=current)
    f.temp_c = np.floor(thermal.simulate(f.heat_proxy_w, 1.0, thermal.ThermalParams())[1:] + 0.5)
    out = detectors.ResidualDetector(cal).run(f)
    first = np.flatnonzero(out.alarm.any(axis=1))[0]
    assert 300 <= first < 360
    assert out.fault_joint[first] == "left_knee"
    assert out.signals["current_z"][first, KNEE] > cal.thresholds["current"]


def test_residual_sees_heat_the_current_does_not_explain():
    base, cal = healthy_calibration()
    heat = np.full((900, J), 0.05 * 7.4)
    heat[:, KNEE] = 1.0
    params = thermal.ThermalParams()
    temps = thermal.simulate(heat[:300], 1.0, params)
    poor = thermal.simulate(heat[300:], 1.0, params.scaled(resistance=2.0), start_c=temps[-1])
    true = np.concatenate([temps, poor[1:]])
    current = heat / 7.4
    f = features(seconds=900, current=current)
    f.temp_c = np.floor(true[1:] + 0.5)
    cal.baselines["walk"]["current_a"]["mean"] = list(current[0])
    out = detectors.ResidualDetector(cal).run(f)
    assert not out.alarm[:300].any()
    alarmed = np.flatnonzero(out.alarm[:, KNEE])
    assert alarmed.size and alarmed[0] > 300
    assert out.signals["heat_unexplained_w"][-1, KNEE] > 0.3
    assert out.signals["thermal_z"][alarmed[0], KNEE] >= cal.thresholds["thermal"]
    assert out.likely_fault[alarmed[0], KNEE] == "poor_cooling"


def test_fit_thermal_baseline_is_the_spread_of_the_unexplained_heat_of_healthy_runs():
    params = thermal.ThermalParams()
    runs = []
    for scale in (0.9, 1.1):  # two units whose R_th differ by 20 %
        f = features(seconds=900, current=0.5 / 7.4)
        true = thermal.simulate(f.heat_proxy_w, 1.0, params.scaled(resistance=scale))
        f.temp_c = np.floor(true[1:] + 0.5)
        runs.append(f)
    fitted = detectors.fit_thermal_baseline(runs, [1.0] * J, detectors.DEFAULT_KALMAN)
    # 0.5 W into R_th 10 % off reads as about 0.05 W of heat the model does not explain
    assert abs(fitted["mean"][KNEE]) < 0.02
    assert 0.02 < fitted["std"][KNEE] < 0.07
    assert fitted["std"][KNEE] >= detectors.STD_FLOOR["heat_unexplained_w"]


def test_residual_time_to_limit_comes_from_the_thermal_model():
    base, cal = healthy_calibration()
    current = np.full((900, J), 0.05)
    current[:, KNEE] = 3.0 / 7.4  # 3 W: steady 25 + 72 = 97 degC
    f = features(seconds=900, current=current)
    temps = thermal.simulate(f.heat_proxy_w, 1.0, thermal.ThermalParams())
    f.temp_c = np.floor(temps[1:] + 0.5)
    cal.baselines["walk"]["current_a"]["mean"] = list(current[0])
    out = detectors.ResidualDetector(cal).run(f)
    k = 200
    truth = thermal.time_to_limit_s(temps[k + 1, KNEE], 3.0, thermal.ThermalParams())
    assert out.time_to_limit_s[k, KNEE] == pytest.approx(truth, rel=0.1)
    assert math.isinf(out.time_to_limit_s[k, 0])


def test_residual_calls_a_rise_in_every_leg_an_overload():
    base, cal = healthy_calibration()
    current = np.full((600, J), 0.05)
    current[300:, LEGS] = 0.075
    f = features(current=current)
    f.temp_c = np.floor(thermal.simulate(f.heat_proxy_w, 1.0, thermal.ThermalParams())[1:] + 0.5)
    out = detectors.ResidualDetector(cal).run(f)
    first = np.flatnonzero(out.alarm.any(axis=1))[0]
    assert first >= 300
    assert out.fault_kind[first] == "overload"
    assert out.fault_joint[first] == "trunk"


def test_residual_calls_a_joint_that_stopped_moving_a_jam():
    base, cal = healthy_calibration()
    cal.baselines["walk"]["travel_rad"]["std"] = [0.02] * J
    travel = np.full((600, J), 0.3)
    track = np.full((600, J), 0.1)
    travel[300:, KNEE] = 0.01
    track[300:, KNEE] = 0.3
    f = features(travel=travel, track=track)
    f.temp_c = np.floor(thermal.simulate(f.heat_proxy_w, 1.0, thermal.ThermalParams())[1:] + 0.5)
    out = detectors.ResidualDetector(cal).run(f)
    first = np.flatnonzero(out.alarm.any(axis=1))[0]
    assert out.fault_joint[first] == "left_knee"
    assert out.likely_fault[first, KNEE] == "jam"


@pytest.mark.parametrize("make", ["baseline", "symmetry", "residual"])
def test_detectors_only_use_the_past(make):
    _, cal = healthy_calibration()
    current = np.full((600, J), 0.05)
    current[200:, KNEE] = 0.09
    f = features(current=current, temp=40.0)
    changed = features(current=current, temp=40.0)
    changed.current_a[400:] *= 3.0
    changed.heat_proxy_w[400:] *= 3.0
    changed.temp_c[400:] += 20.0
    detector = {"baseline": detectors.BaselineDetector(), "symmetry": detectors.SymmetryDetector(cal),
                "residual": detectors.ResidualDetector(cal)}[make]
    a, b = detector.run(f), detector.run(changed)
    for name in ("alarm", "score", "confidence"):
        np.testing.assert_array_equal(getattr(a, name)[:399], getattr(b, name)[:399])


@pytest.mark.parametrize("make", ["baseline", "symmetry", "residual"])
def test_every_output_is_complete(make):
    _, cal = healthy_calibration()
    detector = {"baseline": detectors.BaselineDetector(), "symmetry": detectors.SymmetryDetector(cal),
                "residual": detectors.ResidualDetector(cal)}[make]
    out = detector.run(features())
    for name in ("alarm", "score", "likely_fault", "confidence", "time_to_limit_s"):
        assert getattr(out, name).shape == (600, J)
    assert ((out.score >= 0) & (out.score <= 100)).all()
    assert ((out.confidence >= 0) & (out.confidence <= 1)).all()
    assert out.signals, "a score must show the signals behind it"


def test_calibration_round_trips_through_json(tmp_path):
    _, cal = healthy_calibration()
    path = cal.save(tmp_path / "cal.json")
    assert detectors.Calibration.load(path).to_dict() == cal.to_dict()


# ---------------------------------------------------------------- fitting on healthy runs


def test_fit_baselines_takes_mean_and_spread_of_the_smoothed_features():
    runs = []
    for level in (0.04, 0.06):
        f = features(current=level)
        runs.append(f)
    fitted = detectors.fit_baselines(runs)
    assert fitted["current_a"]["mean"][KNEE] == pytest.approx(0.05)
    assert fitted["current_a"]["std"][KNEE] == pytest.approx(0.01, rel=0.05)
    # a feature that never moves still gets a spread, so a z-score stays finite
    assert fitted["track_rms_rad"]["std"][KNEE] >= detectors.STD_FLOOR["track_rms_rad"]


def test_fit_heat_factor_finds_how_much_of_the_proxy_becomes_heat():
    runs = []
    for level in (0.05, 0.1):
        f = features(seconds=900, current=level)
        true_heat = 0.8 * f.heat_proxy_w
        f.temp_c = np.floor(thermal.simulate(true_heat, 1.0, thermal.ThermalParams())[1:] + 0.5)
        runs.append(f)
    factor = detectors.fit_heat_factor(runs)
    assert factor[KNEE] == pytest.approx(0.8, abs=0.05)


def test_fit_heat_factor_keeps_1_where_the_heat_is_too_small_to_read():
    f = features(seconds=900, current=0.0005)
    f.temp_c = np.full_like(f.temp_c, 25.0)
    assert detectors.fit_heat_factor([f])[KNEE] == pytest.approx(1.0, abs=0.05)


def test_features_until_keeps_the_windows_that_end_by_then():
    f = features(seconds=600)
    cut = f.until(200.0)
    assert len(cut.t) == 200 and cut.t[-1] == 200.0
    assert cut.current_a.shape == (200, J) and cut.vin_v.shape == (200,)
    np.testing.assert_array_equal(cut.temp0_c, f.temp0_c)


@pytest.mark.parametrize("name", ["residual", "symmetry"])
def test_the_alarm_is_any_channel_over_its_threshold(name):
    _, cal = healthy_calibration()
    current = np.full((600, J), 0.05)
    current[300:, KNEE] = 0.09
    track = np.full((600, J), 0.1)
    track[350:, RKNEE] = 0.14
    f = features(current=current, track=track)
    f.temp_c = np.floor(thermal.simulate(f.heat_proxy_w, 1.0, thermal.ThermalParams())[1:] + 0.5)
    detector = detectors.ResidualDetector(cal) if name == "residual" else detectors.SymmetryDetector(cal)
    stats = detector.channel_stats(f)
    level = np.max(np.stack([stats[c] / cal.thresholds[c] for c in detector.channels]), axis=0)
    out = detector.run(f)
    np.testing.assert_allclose(out.score, detectors.score_from_level(level))
    np.testing.assert_array_equal(out.alarm, (level >= 1.0) & (f.t[:, None] >= detectors.WARMUP_S))


def test_fit_scenario_gives_every_number_the_detectors_read():
    runs = [features(seconds=600, current=level) for level in (0.04, 0.06)]
    for f in runs:
        f.temp_c = np.floor(thermal.simulate(f.heat_proxy_w, 1.0, thermal.ThermalParams())[1:] + 0.5)
    cal = detectors.Calibration.default()
    cal.set_scenario("walk", detectors.fit_scenario(runs, "walk", cal.kalman))
    assert set(cal.baselines["walk"]) == set(detectors.RESIDUAL_FEATURES) | {"heat_unexplained_w"}
    assert len(cal.heat_factor["walk"]) == J and "walk" in cal.symmetry
    detectors.ResidualDetector(cal).run(runs[0])
    detectors.SymmetryDetector(cal).run(runs[0])
    turn = detectors.fit_scenario(runs, "turn_left", cal.kalman)
    assert "symmetry" not in turn


def test_fit_symmetry_learns_the_healthy_left_right_ratio():
    current = np.full((600, J), 0.05)
    current[:, KNEE] = 0.025  # a healthy duck that loads its right knee twice as much
    fitted = detectors.fit_symmetry([features(current=current)])
    knee_pair = detectors.LEG_PARTS.index("knee")
    assert fitted["heat"]["mean"][knee_pair] == pytest.approx(math.log(0.5), abs=0.01)
