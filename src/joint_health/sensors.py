"""What the robot sees of a run: the bus signals robotd reads, at its rates and resolutions.

The detectors get an :class:`Observed` and nothing else: no heat, torque, friction, true
temperature or fault label ever reaches them (PLAN.md section 6).

=========================  ======  ==================  =========================
Signal                     Rate    Resolution          Noise
=========================  ======  ==================  =========================
joint position             50 Hz   2 pi / 4096 rad     uniform +/-0.001 rad
joint velocity             50 Hz   0.229 rev/min       uniform +/-0.25 rad/s
target                     50 Hz   exact               none
supply current magnitude   50 Hz   1 mA                uniform +/-5 mA (estimate)
supply voltage             1 Hz    0.1 V               none
temperature                1 Hz    1 degC, rounded     none
=========================  ======  ==================  =========================

The slow readings come at whole seconds; the one at ``k`` s is the latest bus value
before it (the 50 Hz sample just before ``k``, or the first sample at 0 s).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

SOURCES = {
    "position_lsb_rad": "firmware: duck-control bus.rs, present_position at 4096 counts per turn",
    "position_noise_rad": "open data: microduck_rl microduck_velocity_env_cfg.py, training "
                          "observation noise on joint_pos, +/-0.001 rad",
    "velocity_lsb_radps": "firmware: duck-control bus.rs, present_velocity at 0.229 rev/min per count",
    "velocity_noise_radps": "open data: microduck_rl microduck_velocity_env_cfg.py, training "
                            "observation noise on joint_vel, +/-0.25 rad/s",
    "current_lsb_a": "datasheet: ROBOTIS XL330-M288 Present Current(126), 1 mA, measured at the "
                     "input supply; firmware: bus.rs keeps the magnitude only",
    "current_noise_a": "estimate: +/-5 mA; no data. Confirm by logging currents_ma of a servo "
                       "holding still without load",
    "voltage_lsb_v": "datasheet: ROBOTIS XL330-M288 Present Input Voltage(144), 0.1 V; "
                     "firmware: robotd reads it once a second",
    "temperature_lsb_c": "datasheet: ROBOTIS XL330-M288 Present Temperature(146), 1 degC; "
                         "firmware: robotd reads it once a second",
}


@dataclass(frozen=True)
class SensorModel:
    position_lsb_rad: float = 2.0 * math.pi / 4096.0
    position_noise_rad: float = 0.001
    velocity_lsb_radps: float = 0.229 * 2.0 * math.pi / 60.0
    velocity_noise_radps: float = 0.25
    current_lsb_a: float = 0.001
    current_noise_a: float = 0.005
    voltage_lsb_v: float = 0.1
    temperature_lsb_c: float = 1.0
    #: factor on every noise half width (0 leaves the resolution only)
    noise_scale: float = 1.0


@dataclass
class Observed:
    """One run as the robot logs it."""

    run_id: str
    scenario: str  # what the robot was told to do; the daemon knows its own command
    joint_names: tuple
    t: np.ndarray  # [s] 50 Hz
    q: np.ndarray  # [rad]
    dq: np.ndarray  # [rad/s]
    q_target: np.ndarray  # [rad]
    current_a: np.ndarray  # [A] supply current magnitude
    t_slow: np.ndarray  # [s] whole seconds from 0
    temp_c: np.ndarray  # [degC] whole degrees
    vin_v: np.ndarray  # [V]


def _quantize(values, lsb):
    return np.round(np.asarray(values, dtype=float) / lsb) * lsb


def observe(rec, true_temps_c, model: SensorModel = SensorModel()) -> Observed:
    """The bus readings of recording ``rec``; ``true_temps_c`` holds one row per whole second.

    Noise is drawn from the run's seed, so the same run always reads the same.
    """
    rng = np.random.default_rng([int(rec.spec.seed), 0x5E5])
    scale = model.noise_scale

    def noisy(values, half_width):
        values = np.asarray(values, dtype=float)
        return values + rng.uniform(-half_width, half_width, values.shape) * scale

    n = len(rec.t)
    seconds = int(round(n * 0.02))
    slow = np.concatenate([[0], np.arange(1, seconds + 1) * 50 - 1]).astype(int)
    temps = np.asarray(true_temps_c, dtype=float)[: seconds + 1]
    return Observed(
        run_id=rec.spec.run_id,
        scenario=rec.spec.scenario,
        joint_names=tuple(rec.joint_names),
        t=np.asarray(rec.t, dtype=float),
        q=_quantize(noisy(rec.q, model.position_noise_rad), model.position_lsb_rad),
        dq=_quantize(noisy(rec.dq, model.velocity_noise_radps), model.velocity_lsb_radps),
        q_target=np.asarray(rec.q_target),
        current_a=np.abs(_quantize(noisy(rec.supply_a, model.current_noise_a), model.current_lsb_a)),
        t_slow=np.arange(seconds + 1, dtype=float),
        temp_c=np.floor(temps / model.temperature_lsb_c + 0.5) * model.temperature_lsb_c,
        vin_v=_quantize(np.asarray(rec.vin, dtype=float)[slow], model.voltage_lsb_v),
    )
