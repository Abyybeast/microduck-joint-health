"""Motor electrical model: phase current, supply current and heat.

Reference numbers come from PLAN.md section 4 (copper loss only, R = 2.52 ohm)
and from "Trap 2" in section 2 (phase current against supply current).
"""

import numpy as np
import pytest

from joint_health import motor

R_REF = 2.52  # ohm, PLAN.md section 4 reference table
KT_METAL = 0.353  # Nm/A, BAM fit for the metal-gear XL330
R_METAL = 2.524  # ohm, BAM fit for the metal-gear XL330
V_IN = 7.4  # V


@pytest.mark.parametrize(
    ("current_a", "heat_w"),
    [(0.50, 0.63), (0.86, 1.86), (1.00, 2.52), (1.71, 7.37)],
)
def test_copper_loss_matches_plan_reference_table(current_a, heat_w):
    assert motor.copper_loss(current_a, R_REF) == pytest.approx(heat_w, abs=0.01)


def test_phase_current_is_torque_over_kt_and_keeps_the_sign():
    assert motor.phase_current(0.353, KT_METAL) == pytest.approx(1.0)
    assert motor.phase_current(-0.1765, KT_METAL) == pytest.approx(-0.5)


def test_phase_current_broadcasts_per_joint_constants():
    torque = np.array([0.353, 0.366])
    kt = np.array([0.353, 0.366])
    np.testing.assert_allclose(motor.phase_current(torque, kt), [1.0, 1.0])


def test_terminal_voltage_adds_resistive_drop_and_back_emf():
    # 0.5 A through 2.524 ohm while turning at 2 rad/s
    assert motor.terminal_voltage(0.5, R_METAL, KT_METAL, 2.0) == pytest.approx(
        0.5 * 2.524 + 0.353 * 2.0
    )


def test_standing_knee_draws_about_3_ma_from_the_supply_at_100_ma_phase():
    voltage = motor.terminal_voltage(0.100, R_METAL, KT_METAL, 0.0)
    supply = motor.supply_current(0.100, voltage, V_IN)
    assert 0.003 < supply < 0.004


def test_stall_at_the_1_a_supply_limit_is_about_1_71_a_phase():
    phase = np.sqrt(V_IN * 1.0 / R_REF)
    voltage = motor.terminal_voltage(phase, R_REF, KT_METAL, 0.0)
    assert phase == pytest.approx(1.71, abs=0.01)
    assert motor.supply_current(phase, voltage, V_IN) == pytest.approx(1.0)


def test_heat_from_supply_equals_copper_loss_for_any_torque_and_speed():
    rng = np.random.default_rng(0)
    torque = rng.uniform(-0.6, 0.6, 500)
    omega = rng.uniform(-6.0, 6.0, 500)
    current = motor.phase_current(torque, KT_METAL)
    voltage = motor.terminal_voltage(current, R_METAL, KT_METAL, omega)
    supply = motor.supply_current(current, voltage, V_IN)

    heat = motor.heat_from_supply(V_IN, supply, torque, omega)

    np.testing.assert_allclose(heat, motor.copper_loss(current, R_METAL), atol=1e-12)


def test_back_driven_motor_returns_current_to_the_supply_but_still_heats():
    # torque opposes a fast motion: mechanical power flows into the motor
    torque, omega = 0.1, -6.0
    current = motor.phase_current(torque, KT_METAL)
    voltage = motor.terminal_voltage(current, R_METAL, KT_METAL, omega)
    supply = motor.supply_current(current, voltage, V_IN)

    assert supply < 0.0
    assert motor.heat_from_supply(V_IN, supply, torque, omega) > 0.0


def test_friction_loss_is_positive_when_friction_opposes_the_motion():
    assert motor.friction_loss(-0.02, 3.0) == pytest.approx(0.06)
    assert motor.friction_loss(0.02, -3.0) == pytest.approx(0.06)
