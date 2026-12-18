"""Every input the live simulation reads, with its unit, limits and source.

The web page draws one row per entry and the Report tab counts the sources. Each
source starts with its class (see :data:`SOURCE_CLASSES`): a value with no class
is a bug, and ``test_every_source_has_a_known_class`` fails on it.

``reset: True`` rows take effect when the run restarts; ``kind: "fixed"`` rows
are shown with their source but cannot be changed in this build.
"""

from __future__ import annotations

from .. import gait, thermal
from .. import sim_runner as sr

SOURCE_CLASSES = (
    "design", "board", "cad", "firmware", "measured:", "datasheet:", "vendor:", "standard:",
    "patent:", "open data:", "derived:", "sim:", "study:", "scenario", "project placeholder",
    "estimate:", "no data:",
)

INFER = "design: microduck_rl scripts/infer_policy.py"
PLAN8 = "design: PLAN.md section 8, the M0 probe"
_THERMAL = thermal.ThermalParams()  # the defaults of PLAN.md section 4
THERMAL_IDS = ("capacity_j_per_k", "resistance_k_per_w", "ambient_c", "limit_c")

#: live operator inputs; the limits are upstream's walking command limits "matching training ranges"
COMMANDS = [
    {"id": "vx", "label": "Forward speed command", "unit": "m/s", "value": 0.0, "min": -0.3, "max": 0.3,
     "step": 0.01, "digits": 2, "source": f"{INFER}, vel_min_x / vel_max_x (walking)"},
    {"id": "vy", "label": "Sideways speed command", "unit": "m/s", "value": 0.0, "min": -0.2, "max": 0.2,
     "step": 0.01, "digits": 2, "source": f"{INFER}, vel_min_y / vel_max_y (walking)"},
    {"id": "wz", "label": "Turn rate command", "unit": "rad/s", "value": 0.0, "min": -1.5, "max": 1.5,
     "step": 0.05, "digits": 2, "source": f"{INFER}, vel_max_ang (walking)"},
]
COMMAND_LIMITS = {c["id"]: (c["min"], c["max"]) for c in COMMANDS}

MODES = [
    ("policy", "Policy walk (velstand v11)"),
    ("gantry_hold", "Gantry, hold the home pose"),
    ("gantry_squat", "Gantry, open-loop squat"),
]

PARAMS = [
    # Drive: what moves the joints. All take effect at the next reset.
    {"id": "mode", "group": "Drive", "label": "Driven by", "kind": "select", "options": MODES,
     "value": "policy", "reset": True,
     "source": "design: PLAN.md section 8 (gantry probe, M0) and M1 (walking policy)"},
    {"id": "command_delay", "group": "Drive", "label": "BAM command delay, 3 to 6 steps", "kind": "bool",
     "value": True, "reset": True,
     "source": "design: microduck_rl AGENTS.md, the delay of training (BAM_DELAY_MIN_LAG / MAX_LAG)"},
    {"id": "seed", "group": "Drive", "label": "Seed of the delay draws", "kind": "number", "unit": "",
     "value": 0, "min": 0, "max": 2**31 - 1, "rec": [0, 99], "step": 1, "digits": 0, "reset": True,
     "source": "scenario"},
    # Supply
    {"id": "vin", "group": "Supply", "label": "Battery voltage", "kind": "number", "unit": "V",
     "value": 7.4, "min": 6.0, "max": None, "rec": [6.5, 8.2], "step": 0.1, "digits": 2, "reset": True,
     "rec_note": "training samples the battery voltage in 6.5 to 8.2 V (infer_policy.py BAM_VIN_RANGE)",
     "lim_note": "BAM floors the effective voltage at 6.0 V (BAM_VIN_MIN)",
     "source": f"{INFER}, --vin default"},
    {"id": "vin_drop_gain", "group": "Supply", "label": "Voltage sag per summed torque", "kind": "number",
     "unit": "V/(N m)", "value": 0.1, "min": 0.0, "max": None, "rec": [0.0, 0.2], "step": 0.01,
     "digits": 3, "reset": True,
     "rec_note": "training samples the sag gain in 0 to 0.2 V/(N m) (BAM_VIN_DROP_GAIN_RANGE)",
     "lim_note": "a sag cannot raise the voltage",
     "source": f"{INFER}, --vin-drop-gain default"},
    {"id": "vin_min", "group": "Supply", "label": "Effective voltage floor", "kind": "fixed", "unit": "V",
     "value": 6.0, "digits": 1, "source": f"{INFER}, BAM_VIN_MIN"},
    # Thermal: one node per servo (PLAN.md section 4). Every servo starts at the ambient temperature.
    {"id": "capacity_j_per_k", "group": "Thermal", "label": "Heat capacity of one servo, C", "kind": "number",
     "unit": "J/K", "value": _THERMAL.capacity_j_per_k, "min": 0.1, "max": None,
     "rec": [0.7 * _THERMAL.capacity_j_per_k, 1.3 * _THERMAL.capacity_j_per_k], "step": 0.05, "digits": 2,
     "reset": True, "rec_note": "the +/-30 % of the GATE 2 sensitivity study (PLAN.md section 4)",
     "lim_note": "a heat capacity must be positive", "source": thermal.SOURCES["capacity_j_per_k"]},
    {"id": "resistance_k_per_w", "group": "Thermal", "label": "Thermal resistance, servo to air, R_th",
     "kind": "number", "unit": "K/W", "value": _THERMAL.resistance_k_per_w, "min": 0.1, "max": None,
     "rec": [0.7 * _THERMAL.resistance_k_per_w, 1.3 * _THERMAL.resistance_k_per_w], "step": 0.1, "digits": 1,
     "reset": True, "rec_note": "the +/-30 % of the GATE 2 sensitivity study (PLAN.md section 4)",
     "lim_note": "a thermal resistance must be positive", "source": thermal.SOURCES["resistance_k_per_w"]},
    {"id": "ambient_c", "group": "Thermal", "label": "Air temperature, and every servo at the start", "kind": "number",
     "unit": "°C", "value": _THERMAL.ambient_c, "min": -273.15, "max": None, "rec": [-5.0, 70.0], "step": 0.5,
     "digits": 1, "reset": True,
     "rec_note": "datasheet: ROBOTIS XL330-M288-T, operating temperature -5 to +70 °C",
     "lim_note": "below absolute zero", "source": thermal.SOURCES["ambient_c"]},
    {"id": "limit_c", "group": "Thermal", "label": "Temperature Limit(31) of the servo firmware", "kind": "number",
     "unit": "°C", "value": _THERMAL.limit_c, "min": 0.0, "max": 100.0, "rec": [0.0, 70.0], "step": 1.0,
     "digits": 0, "reset": True,
     "rec_note": "the data sheet's operating range ends at +70 °C",
     "lim_note": "the firmware accepts 0 to 100 °C (Temperature Limit(31))", "source": thermal.SOURCES["limit_c"]},
    {"id": "time_constant_s", "group": "Thermal", "label": "Thermal time constant, R_th C", "kind": "fixed",
     "unit": "s", "value": _THERMAL.time_constant_s, "digits": 0, "source": "derived: R_th times C"},
    # Simulation settings that the BAM fit and the policy are tied to
    {"id": "timestep", "group": "Simulation", "label": "Physics step", "kind": "fixed", "unit": "ms",
     "value": 5.0, "digits": 0, "source": "design: PLAN.md section 8, the step of the BAM fit and the policies"},
    {"id": "policy_period", "group": "Simulation", "label": "Policy period", "kind": "fixed", "unit": "ms",
     "value": sr.POLICY_PERIOD_S * 1000, "digits": 0, "source": f"{INFER}, decimation 4 over 5 ms"},
    {"id": "kp_fw", "group": "Simulation", "label": "Servo firmware stiffness", "kind": "fixed", "unit": "firmware units",
     "value": 200.0, "digits": 0, "source": f"{INFER}, BAM_KP_FW"},
    {"id": "fall_tilt", "group": "Simulation", "label": "Fall threshold, trunk tilt", "kind": "fixed",
     "unit": "deg", "value": gait.FALL_TILT_DEG, "digits": 0,
     "source": "design: upstream velstand bench, a duck past 60 deg counts as fallen"},
    {"id": "home_z", "group": "Simulation", "label": "Trunk height at start", "kind": "fixed", "unit": "mm",
     "value": sr.HOME_TRUNK_Z * 1000, "digits": 0, "source": f"{INFER}, main(), initial trunk z"},
    # Gantry probe (gantry modes only)
    {"id": "gantry_kp", "group": "Gantry probe", "label": "Gantry position stiffness", "kind": "fixed",
     "unit": "N/m", "value": sr.GANTRY_KP, "digits": 0, "source": PLAN8},
    {"id": "gantry_kd", "group": "Gantry probe", "label": "Gantry position damping", "kind": "fixed",
     "unit": "N s/m", "value": sr.GANTRY_KD, "digits": 1, "source": PLAN8},
    {"id": "gantry_tilt_kp", "group": "Gantry probe", "label": "Gantry tilt stiffness", "kind": "fixed",
     "unit": "N m", "value": sr.GANTRY_TILT_KP, "digits": 1, "source": PLAN8},
    {"id": "gantry_tilt_kd", "group": "Gantry probe", "label": "Gantry tilt damping", "kind": "fixed",
     "unit": "N m s/rad", "value": sr.GANTRY_TILT_KD, "digits": 2, "source": PLAN8},
    {"id": "squat_amplitude", "group": "Gantry probe", "label": "Squat amplitude k", "kind": "fixed",
     "unit": "rad", "value": sr.SQUAT_AMPLITUDE, "digits": 2, "source": PLAN8},
    {"id": "squat_frequency", "group": "Gantry probe", "label": "Squat frequency", "kind": "fixed",
     "unit": "Hz", "value": sr.SQUAT_FREQUENCY_HZ, "digits": 1, "source": PLAN8},
]
DEFAULT_SETTINGS = {p["id"]: p["value"] for p in PARAMS if p["kind"] != "fixed"}

#: rows of the scenario panel; values are typed per row
FAULT_KINDS = {
    "friction": {"label": "Joint friction factor", "unit": "x fit", "value": 5.0, "min": 0.0,
                 "lim_note": "a friction magnitude cannot be negative",
                 "note": "scales every BAM friction magnitude of the joint; 1 is the fit",
                 "source": "scenario"},
    "mass": {"label": "Mass on the trunk", "unit": "kg", "value": 0.2, "min": 0.0,
             "lim_note": "a negative mass does not exist",
             "note": "a point mass at the trunk centre of mass", "source": "scenario"},
}

#: built-in test sequences: (start [s], (vx, vy, wz)) steps, then the length of the run.
#: The commands are GATE 1's (walk 0.3 m/s, turn 1.0 rad/s).
SEQUENCES = {
    "stand": {"label": "Stand 10 s", "steps": [(0.0, (0.0, 0.0, 0.0))], "length_s": 10.0},
    "walk": {"label": "Walk 0.3 m/s, 20 s", "steps": [(0.0, (0.3, 0.0, 0.0))], "length_s": 20.0},
    "turn_left": {"label": "Turn left 1.0 rad/s, 10 s", "steps": [(0.0, (0.0, 0.0, 1.0))], "length_s": 10.0},
    "turn_right": {"label": "Turn right 1.0 rad/s, 10 s", "steps": [(0.0, (0.0, 0.0, -1.0))],
                   "length_s": 10.0},
    "gate1_cycle": {"label": "GATE 1 cycle, 30 s", "length_s": 30.0, "steps": [
        (0.0, (0.0, 0.0, 0.0)), (5.0, (0.3, 0.0, 0.0)), (15.0, (0.0, 0.0, 1.0)),
        (20.0, (0.0, 0.0, -1.0)), (25.0, (0.0, 0.0, 0.0))]},
}

BAM_SOURCE = "open data: Rhoban/bam @7aa9bb8, params/{motor}/m6.json (an effective fit, not a data-sheet value)"
#: BAM parameters shown per servo type, with units
BAM_UNITS = {
    "kt": "N m/A", "R": "ohm", "armature": "kg m^2", "q_offset": "rad", "friction_base": "N m",
    "friction_stribeck": "N m", "load_friction_motor": "", "load_friction_external": "",
    "load_friction_motor_stribeck": "", "load_friction_external_stribeck": "",
    "load_friction_motor_quad": "1/(N m)", "load_friction_external_quad": "1/(N m)",
    "dtheta_stribeck": "rad/s", "alpha": "", "friction_viscous": "N m s/rad", "current_limit": "A",
}


def source_class(source: str) -> str | None:
    """The class a source text starts with, or None when it starts with none."""
    text = (source or "").strip().lower()
    for cls in SOURCE_CLASSES:
        if text.startswith(cls):
            return cls.rstrip(":")
    return None


DEFAULT_SERVO = "xl330"  # upstream's BAM motor for every joint its overrides do not name


def servo_of(joint: str, overrides) -> str:
    """The BAM servo model of one joint: the first override pattern that matches it, else the default."""
    import re

    return next((m for pattern, m in overrides if re.fullmatch(pattern, joint)), DEFAULT_SERVO)


def servo_rows(joint_names, motor_params: dict, overrides) -> list[dict]:
    """Fixed rows of the BAM model, one per parameter and servo type in use."""
    types = []  # (motor name, index of a joint that uses it)
    for index, name in enumerate(joint_names):
        motor_name = servo_of(name, overrides)
        if motor_name not in [t for t, _ in types]:
            types.append((motor_name, index))
    rows = []
    for motor_name, index in types:
        gears = "metal gears" if "MG" in motor_name else "plastic gears"
        joints = [n for n in joint_names if servo_of(n, overrides) == motor_name]
        for key, values in motor_params.items():
            rows.append({
                "id": f"bam_{motor_name}_{key}", "group": f"Servo model {motor_name} ({gears})",
                "label": key, "kind": "fixed", "unit": BAM_UNITS.get(key, ""),
                "value": float(values[index]), "digits": 5,
                "source": BAM_SOURCE.format(motor=motor_name),
                "note": f"{len(joints)} joints: {', '.join(joints)}",
            })
    return rows


def provenance(rows) -> dict:
    """Count of input rows per source class."""
    counts: dict[str, int] = {}
    for row in rows:
        cls = source_class(row["source"]) or "unknown"
        counts[cls] = counts.get(cls, 0) + 1
    return counts
