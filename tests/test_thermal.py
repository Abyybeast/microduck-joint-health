"""One thermal node per servo (PLAN.md section 4)."""

import math

import numpy as np
import pytest

from joint_health import motor, thermal

R_TABLE = 2.52  # ohm, the resistance PLAN.md uses for its reference table
P = thermal.ThermalParams()  # C 13.5 J/K, R_th 24 K/W, 25 degC ambient, 70 degC limit


def test_default_parameters_are_the_plan_values_with_their_sources():
    assert (P.capacity_j_per_k, P.resistance_k_per_w, P.ambient_c, P.limit_c) == (13.5, 24.0, 25.0, 70.0)
    assert P.time_constant_s == pytest.approx(324.0)
    for key in ("capacity_j_per_k", "resistance_k_per_w", "ambient_c"):
        assert thermal.SOURCES[key].startswith("estimate:")
    assert thermal.SOURCES["limit_c"].startswith("datasheet:")


@pytest.mark.parametrize(
    "current_a, heat_w, steady_c, to_limit_s",
    [
        (0.50, 0.63, 40.0, math.inf),  # never
        (0.86, 1.86, 70.0, math.inf),  # borderline: steady state just under the limit
        (1.00, 2.52, 85.0, 440.0),
        (1.71, 7.37, None, 95.0),  # does not reach a steady state before the limit
    ],
)
def test_the_reference_table_of_plan_section_4(current_a, heat_w, steady_c, to_limit_s):
    heat = thermal.heat_w(current_a, R_TABLE)
    assert heat == pytest.approx(heat_w, abs=0.01)
    if steady_c is not None:
        assert thermal.steady_state_c(heat, P) == pytest.approx(steady_c, abs=0.6)
    time = thermal.time_to_limit_s(P.ambient_c, heat, P)
    if math.isinf(to_limit_s):
        assert math.isinf(time)
    else:
        assert time == pytest.approx(to_limit_s, rel=0.01)


def test_the_stall_row_is_the_whole_supply_power_turned_into_heat():
    # 1 A from a 7.4 V supply with the joint not moving: every watt heats the winding
    stall_heat = motor.heat_from_supply(7.4, 1.0, torque=0.5, omega=0.0)
    current = math.sqrt(stall_heat / R_TABLE)
    assert current == pytest.approx(1.71, abs=0.005)
    assert thermal.heat_w(current, R_TABLE) == pytest.approx(stall_heat)


def test_friction_heat_adds_to_copper_heat():
    assert thermal.heat_w(1.0, R_TABLE, friction_w=0.3) == pytest.approx(2.82)


def test_time_to_limit_is_zero_at_or_above_the_limit_and_works_per_joint():
    assert thermal.time_to_limit_s(70.0, 5.0, P) == 0.0
    assert thermal.time_to_limit_s(75.0, 0.0, P) == 0.0
    times = thermal.time_to_limit_s(np.array([25.0, 25.0, 71.0]), np.array([0.63, 2.52, 0.0]), P)
    assert math.isinf(times[0]) and times[1] == pytest.approx(441.6, abs=0.5) and times[2] == 0.0


def test_simulation_crosses_the_limit_when_the_formula_says():
    dt = 0.1
    temps = thermal.simulate(np.full(6000, 2.52), dt, P)
    first = int(np.argmax(temps >= P.limit_c))
    assert first * dt == pytest.approx(thermal.time_to_limit_s(P.ambient_c, 2.52, P), abs=dt)


def test_simulation_matches_an_independent_ode_solver():
    solve_ivp = pytest.importorskip("scipy.integrate").solve_ivp

    rng = np.random.default_rng(3)
    dt = 2.0
    heat = rng.uniform(0.0, 3.0, size=300)  # piecewise constant over each sample

    # the heat jumps at every sample boundary, so the solver restarts there
    reference = [P.ambient_c]
    for power in heat:
        def rhs(_t, y, power=power):
            return [(power - (y[0] - P.ambient_c) / P.resistance_k_per_w) / P.capacity_j_per_k]

        reference.append(solve_ivp(rhs, (0.0, dt), [reference[-1]], rtol=1e-11, atol=1e-11).y[0, -1])
    assert np.max(np.abs(thermal.simulate(heat, dt, P) - np.array(reference))) < 1e-6


def test_energy_balance_closes_heat_in_equals_stored_plus_lost():
    rng = np.random.default_rng(7)
    dt = 0.005
    heat = rng.uniform(0.0, 2.0, size=(40000, 3))  # 200 s on three joints
    temps = thermal.simulate(heat, dt, P, start_c=30.0)
    balance = thermal.energy_balance(heat, dt, P, temps)
    assert balance["heat_in_j"] == pytest.approx(heat.sum(axis=0) * dt)
    closure = balance["heat_in_j"] - balance["stored_j"] - balance["lost_j"]
    assert np.max(np.abs(closure) / balance["heat_in_j"]) < 1e-9
    # lost heat checked against a plain trapezoid sum of (T - T_amb) / R_th
    lost_trapezoid = np.trapezoid(temps - P.ambient_c, dx=dt, axis=0) / P.resistance_k_per_w
    assert balance["lost_j"] == pytest.approx(lost_trapezoid, rel=1e-4)


def test_repeating_a_measured_profile_covers_the_duration_and_keeps_its_shape():
    profile = np.array([[1.0, 0.0], [2.0, 0.5], [3.0, 1.0]])
    long = thermal.repeat_profile(profile, dt=0.5, duration_s=4.0)
    assert long.shape == (8, 2)
    assert np.array_equal(long[:3], profile) and np.array_equal(long[3:6], profile)
    assert np.array_equal(long[6:], profile[:2])


def test_a_repeated_profile_settles_at_the_steady_state_of_its_mean():
    dt = 0.005
    gait = 0.6 + 0.4 * np.sin(2 * np.pi * np.arange(100) * dt / 0.5)  # 0.5 s cycle, mean 0.6 W
    temps = thermal.simulate(thermal.repeat_profile(gait, dt, 3600.0), dt, P)
    last_cycle = temps[-100:]
    assert last_cycle.mean() == pytest.approx(thermal.steady_state_c(0.6, P), abs=0.01)
    assert np.ptp(last_cycle) < 0.01  # the gait ripple is filtered by a 324 s time constant


def test_scaled_parameters_for_the_sensitivity_study():
    low = P.scaled(capacity=0.7, resistance=1.3)
    assert low.capacity_j_per_k == pytest.approx(9.45)
    assert low.resistance_k_per_w == pytest.approx(31.2)
    assert (low.ambient_c, low.limit_c) == (P.ambient_c, P.limit_c)
