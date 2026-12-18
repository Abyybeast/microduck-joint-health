"""One thermal node per servo, and the time left before it reaches its limit.

PLAN.md section 4::

    P_heat = I_phase^2 * R + P_friction
    C * dT/dt = P_heat - (T - T_ambient) / R_th
    T_ss = T_ambient + P_heat * R_th
    time_to_limit = -R_th * C * ln(1 - (T_limit - T) / (T_ss - T))    only if T_ss > T_limit

The whole servo (winding, gears, case) is one node with one temperature. Heat
is taken as constant over each sample, and every step uses the exact solution
of the node for a constant heat, so the result does not depend on the step
size and the energy balance closes to rounding.

``C`` and ``R_th`` are assumptions, the weakest numbers in the project: every
headline result is also run with both at +/-30 % (``ThermalParams.scaled``).
Units are SI except temperatures, which are in degC.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

#: where every parameter comes from (source classes of the lab's data rule)
SOURCES = {
    "capacity_j_per_k": "estimate: 18 g (ROBOTIS XL330-M288-T datasheet) at an assumed 0.75 J/(g K); "
                        "confirm with a heating and cooling test on one servo",
    "resistance_k_per_w": "estimate: about 42 cm^2 of case surface (20 x 34 x 26 mm, ROBOTIS) at an assumed "
                          "h = 10 W/(m^2 K); confirm with the same test, or a robotctl endurance log",
    "ambient_c": "estimate: room temperature, configurable",
    "limit_c": "datasheet: ROBOTIS XL330-M288-T, Temperature Limit(31) default 70 degC, 1 degC steps",
}


@dataclass(frozen=True)
class ThermalParams:
    capacity_j_per_k: float = 13.5  # C, heat capacity of the servo
    resistance_k_per_w: float = 24.0  # R_th, servo to ambient air
    ambient_c: float = 25.0
    limit_c: float = 70.0

    @property
    def time_constant_s(self) -> float:
        return self.capacity_j_per_k * self.resistance_k_per_w

    def scaled(self, capacity: float = 1.0, resistance: float = 1.0) -> "ThermalParams":
        """The same node with ``C`` and ``R_th`` multiplied by the given factors."""
        return replace(self, capacity_j_per_k=self.capacity_j_per_k * capacity,
                       resistance_k_per_w=self.resistance_k_per_w * resistance)


def heat_w(phase_current_a, resistance_ohm, friction_w=0.0):
    """Heat [W] into the servo: copper loss of the phase current plus friction heat."""
    return np.asarray(phase_current_a, dtype=float) ** 2 * resistance_ohm + friction_w


def steady_state_c(heat, params: ThermalParams):
    """Temperature [degC] the node settles at under a constant heat [W]."""
    return params.ambient_c + np.asarray(heat, dtype=float) * params.resistance_k_per_w


def time_to_limit_s(temp_c, heat, params: ThermalParams):
    """Seconds until the node reaches ``limit_c`` at a constant heat.

    0 at or above the limit; ``inf`` when the steady state does not exceed it.
    Scalars give a float, arrays an array.
    """
    temp = np.asarray(temp_c, dtype=float)
    steady = steady_state_c(heat, params)
    temp, steady = np.broadcast_arrays(temp, steady)
    out = np.full(temp.shape, np.inf)
    out[temp >= params.limit_c] = 0.0
    rising = (temp < params.limit_c) & (steady > params.limit_c)
    with np.errstate(divide="ignore", invalid="ignore"):
        fraction = (params.limit_c - temp) / (steady - temp)
        out[rising] = -params.time_constant_s * np.log1p(-fraction[rising])
    return float(out) if out.ndim == 0 else out


def step_c(temp_c, heat, dt: float, params: ThermalParams):
    """Temperature after ``dt`` seconds of a constant heat (exact solution)."""
    steady = steady_state_c(heat, params)
    return steady + (np.asarray(temp_c, dtype=float) - steady) * np.exp(-dt / params.time_constant_s)


def simulate(heat, dt: float, params: ThermalParams, start_c=None):
    """Temperatures [degC] under a heat profile sampled every ``dt`` seconds.

    ``heat`` has one row per sample (and optionally one column per joint), held
    constant over its sample. The result has one row more: the temperature at
    the start of every sample and at the end of the last one. The node starts
    at ``start_c``, by default at ambient.
    """
    from scipy.signal import lfilter  # the same recurrence as step_c, run in C

    heat = np.asarray(heat, dtype=float)
    start = np.broadcast_to(np.asarray(params.ambient_c if start_c is None else start_c, dtype=float),
                            heat.shape[1:])
    decay = np.exp(-dt / params.time_constant_s)
    # rise above ambient: theta[k+1] = decay * theta[k] + (1 - decay) * theta_ss[k]
    rise_ss = np.moveaxis(steady_state_c(heat, params) - params.ambient_c, 0, -1)  # time last: contiguous
    start_rise = start - params.ambient_c
    rise, _ = lfilter([1.0 - decay], [1.0, -decay], np.ascontiguousarray(rise_ss), axis=-1,
                      zi=(decay * start_rise)[..., None])
    rise = np.concatenate([start_rise[..., None], rise], axis=-1)
    return np.moveaxis(rise, -1, 0) + params.ambient_c


def energy_balance(heat, dt: float, params: ThermalParams, temps) -> dict:
    """Heat in, heat stored and heat lost to the air [J] over a simulated profile.

    ``lost_j`` integrates ``(T - T_ambient) / R_th`` exactly over every sample
    from the node's own solution. ``heat_in_j - stored_j - lost_j`` is the
    closure error.
    """
    heat = np.asarray(heat, dtype=float)
    temps = np.asarray(temps, dtype=float)
    tau = params.time_constant_s
    steady = steady_state_c(heat, params)
    # integral over one sample of T(t) - T_amb, with T(t) = T_ss + (T_0 - T_ss) exp(-t / tau)
    excess = (steady - params.ambient_c) * dt + (temps[:-1] - steady) * tau * (1.0 - np.exp(-dt / tau))
    return {
        "heat_in_j": heat.sum(axis=0) * dt,
        "stored_j": params.capacity_j_per_k * (temps[-1] - temps[0]),
        "lost_j": excess.sum(axis=0) / params.resistance_k_per_w,
    }


def repeat_profile(profile, dt: float, duration_s: float):
    """A measured heat profile repeated end to end until it covers ``duration_s``."""
    profile = np.asarray(profile, dtype=float)
    samples = int(round(duration_s / dt))
    reps = -(-samples // profile.shape[0])
    return np.concatenate([profile] * reps, axis=0)[:samples]
