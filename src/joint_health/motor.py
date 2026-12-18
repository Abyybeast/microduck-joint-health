"""Electrical side of a voltage-driven DC servo: currents and heat.

The model is the one BAM uses for the XL330 (``bam.actuator``):

    tau = kt * I_phase            motor torque at the joint
    V   = I_phase * R + kt * omega    terminal voltage, with back-EMF

``kt`` and ``R`` are BAM's *effective* joint-level values, fitted on the
mechanical response of the servo. They are not data-sheet winding values.

Two currents must not be confused (PLAN.md, "Trap 2"):

- the **phase current** ``I_phase = tau / kt`` flows in the winding and heats it;
- the **supply current** ``I_supply = V * I_phase / V_in`` (the duty cycle times
  the phase current) is drawn from the battery, and is what the XL330 reports.

All functions take scalars or numpy arrays and broadcast. Units are SI:
Nm, A, V, ohm, rad/s, W.
"""

from __future__ import annotations

import numpy as np


def phase_current(torque, kt):
    """Winding current [A] that produces ``torque`` [Nm]. Signed."""
    return np.asarray(torque, dtype=float) / kt


def copper_loss(phase_current, resistance):
    """Resistive heat [W] in the winding: ``I^2 * R``."""
    return np.asarray(phase_current, dtype=float) ** 2 * resistance


def terminal_voltage(phase_current, resistance, kt, omega):
    """Voltage [V] across the motor: resistive drop plus back-EMF."""
    return np.asarray(phase_current, dtype=float) * resistance + kt * np.asarray(
        omega, dtype=float
    )


def supply_current(phase_current, voltage, v_in):
    """Current [A] drawn from the supply at ``v_in`` [V].

    Electrical power in is ``voltage * phase_current``; the H-bridge takes it
    from the supply, so ``I_supply = voltage * I_phase / v_in``. Negative when
    the motor is back-driven hard enough to return power.
    """
    return np.asarray(voltage, dtype=float) * phase_current / v_in


def heat_from_supply(v_in, supply_current, torque, omega):
    """Winding heat [W] from signals a real robot exposes.

    Energy balance: electrical power in minus mechanical power out,
    ``v_in * I_supply - tau * omega``. With the motor model above this equals
    :func:`copper_loss`.
    """
    return v_in * np.asarray(supply_current, dtype=float) - np.asarray(
        torque, dtype=float
    ) * omega


def friction_loss(friction_torque, omega):
    """Heat [W] dissipated by a friction torque [Nm] at joint speed ``omega``.

    Friction opposes the motion, so the dissipated power is ``-tau_f * omega``.
    """
    return -np.asarray(friction_torque, dtype=float) * omega
