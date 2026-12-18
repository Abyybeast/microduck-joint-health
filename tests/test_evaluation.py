"""M3 metrics: detection, false alarms per hour, delay, joint identification, time-to-limit error."""

import math

import numpy as np
import pytest

from joint_health import dataset, detectors, evaluate, faults, thermal

J = len(dataset.SERVO_JOINTS)
KNEE = dataset.SERVO_JOINTS.index("left_knee")


def spec(fault=None, run_id="r", scenario="walk"):
    return dataset.RunSpec(run_id=run_id, split="test", scenario=scenario, seed=1, fault=fault,
                           duration_s=600.0, ambient_c=25.0, friction_unit=(1.0,) * J,
                           capacity_unit=(1.0,) * J, resistance_unit=(1.0,) * J)


def output(alarm_spans=(), joint="left_knee", kind="friction", seconds=600, ttl=None):
    """A detector output with the alarm on over ``[start, end)`` seconds for each span."""
    t = np.arange(1, seconds + 1, dtype=float)
    alarm = np.zeros((seconds, J), dtype=bool)
    column = dataset.SERVO_JOINTS.index(joint) if joint in dataset.SERVO_JOINTS else KNEE
    for start, end in alarm_spans:
        alarm[(t >= start) & (t < end), column] = True
    any_alarm = alarm.any(axis=1)
    return detectors.Output(
        detector="test", joint_names=dataset.SERVO_JOINTS, t=t, alarm=alarm,
        score=np.where(alarm, 40.0, 100.0), likely_fault=np.where(alarm, kind, "").astype(object),
        confidence=alarm * 1.0,
        time_to_limit_s=np.full((seconds, J), np.inf) if ttl is None else ttl,
        fault_joint=np.where(any_alarm, joint, "").astype(object),
        fault_kind=np.where(any_alarm, kind, "").astype(object), signals={"x": alarm * 1.0},
    )


def test_alarm_starts_are_the_rising_edges():
    t = np.arange(1, 11, dtype=float)
    on = np.array([0, 1, 1, 0, 0, 1, 0, 1, 1, 1], dtype=bool)
    np.testing.assert_array_equal(evaluate.alarm_starts(t, on), [2.0, 6.0, 8.0])


def test_a_quiet_healthy_run_counts_its_hours_and_no_false_alarm():
    o = evaluate.score_run(spec(), output())
    assert o.false_alarms == 0
    assert o.exposure_h == pytest.approx((600 - detectors.WARMUP_S) / 3600)
    assert o.detected is None


def test_false_alarms_are_counted_per_alarm_not_per_second():
    o = evaluate.score_run(spec(), output([(200, 260), (300, 301)]))
    assert o.false_alarms == 2


def test_an_alarm_during_the_warm_up_is_not_counted():
    early = detectors.WARMUP_S - 20
    o = evaluate.score_run(spec(), output([(early, early + 5)]))
    assert o.false_alarms == 0


def test_detection_delay_runs_from_the_onset():
    fault = faults.Fault("friction", "left_knee", 3.0, 200.0)
    o = evaluate.score_run(spec(fault), output([(245, 600)]))
    assert o.detected and o.delay_s == pytest.approx(45.0)
    assert o.false_alarms == 0
    assert o.exposure_h == pytest.approx((200 - detectors.WARMUP_S) / 3600)
    assert o.joint_correct is True and o.kind_correct is True


def test_an_alarm_already_on_at_onset_is_a_false_alarm_not_a_detection():
    fault = faults.Fault("friction", "left_knee", 3.0, 200.0)
    o = evaluate.score_run(spec(fault), output([(150, 600)]))
    assert o.false_alarms == 1 and not o.detected


def test_wrong_joint_and_wrong_kind_are_scored():
    fault = faults.Fault("jam", "left_knee", 2.0, 200.0)
    o = evaluate.score_run(spec(fault), output([(220, 600)], joint="right_knee", kind="friction"))
    assert o.detected and o.joint_correct is False and o.kind_correct is False


def test_an_overload_has_no_joint_to_identify():
    fault = faults.Fault("overload", None, 200.0, 200.0)
    o = evaluate.score_run(spec(fault), output([(220, 600)], joint="trunk", kind="overload"))
    assert o.detected and o.joint_correct is None and o.kind_correct is True


def test_an_alarm_after_the_fall_does_not_count():
    fault = faults.Fault("jam", "left_knee", 2.0, 200.0)
    o = evaluate.score_run(spec(fault), output([(260, 600)]), fell_at_s=250.0)
    assert not o.detected and o.fell_first


def test_true_time_to_limit_reads_the_crossing_inside_the_run():
    temps = np.zeros((601, J))
    temps[:, KNEE] = np.linspace(25.0, 85.0, 601)  # 70 degC at 450 s
    heat = np.full((600, J), 0.1)
    truth = evaluate.true_time_to_limit(spec(), temps, heat)
    assert truth[100, KNEE] == pytest.approx(350.0, abs=1.0)
    assert truth[500, KNEE] == 0.0


def test_true_time_to_limit_continues_the_last_minute_of_heat_after_the_run():
    params = thermal.ThermalParams()
    heat = np.full((600, J), 0.1)
    heat[:, KNEE] = 2.5  # steady 85 degC, never 70 within 600 s from 25 degC? it is: check by model
    temps = thermal.simulate(heat, 1.0, params)
    truth = evaluate.true_time_to_limit(spec(), temps, heat)
    k = 100
    expected = thermal.time_to_limit_s(temps[k, KNEE], 2.5, params)
    assert truth[k, KNEE] == pytest.approx(expected, abs=1.5)
    assert math.isinf(truth[k, 0])


def test_ttl_errors_are_sampled_where_the_truth_is_within_30_minutes():
    seconds = 600
    truth = np.full((seconds + 1, J), np.inf)
    truth[:, KNEE] = np.linspace(1000.0, 400.0, seconds + 1)
    predicted = np.full((seconds, J), np.inf)
    predicted[:, KNEE] = truth[1:, KNEE] * 1.1
    samples = evaluate.ttl_samples(output(ttl=predicted), truth, every_s=10.0)
    assert len(samples) == len(range(int(detectors.WARMUP_S), 601, 10))
    for s in samples:
        assert s["joint"] == "left_knee"
        assert s["predicted_s"] == pytest.approx(1.1 * s["truth_s"])


def test_summary_puts_the_numbers_together():
    rows = [
        evaluate.score_run(spec(), output([(300, 310)])),
        evaluate.score_run(spec(faults.Fault("friction", "left_knee", 3.0, 200.0)), output([(230, 600)])),
        evaluate.score_run(spec(faults.Fault("friction", "left_knee", 3.0, 200.0)), output()),
    ]
    s = evaluate.summarize(rows)
    assert s["faults"] == 2 and s["detected"] == 1
    assert s["detection_rate"] == pytest.approx(0.5)
    hours = ((600 - detectors.WARMUP_S) + 2 * (200 - detectors.WARMUP_S)) / 3600
    assert s["false_alarms_per_hour"] == pytest.approx(1 / hours)
    assert s["median_delay_s"] == pytest.approx(30.0)
    assert s["joint_accuracy"] == pytest.approx(1.0)
