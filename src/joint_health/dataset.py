"""The M3 run set: run specifications, the tuning/test split, and the simulation of one run.

``docs/m3_design.md`` gives the reasons for every number here. In short: one run is one
scenario for 900 s from a cold start; a fault run is healthy until its onset; each run is
its own unit (room temperature, friction and thermal spread drawn from the split's
generator); the split is by whole run, and the test seeds and severities are never used
for tuning.

A :class:`Recording` keeps what the detectors may later see, at the robot's 50 Hz
(positions, velocities, targets, supply current, supply voltage), plus the heat of every
servo averaged over each second, which only the true thermal node uses.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import faults, gait, motor, thermal

SCENARIOS = ("stand", "walk", "turn_left", "turn_right", "squat")
#: velocity commands (vx [m/s], vy [m/s], wz [rad/s]) of the policy scenarios, as GATE 1
COMMANDS = {
    "stand": (0.0, 0.0, 0.0),
    "walk": (0.3, 0.0, 0.0),
    "turn_left": (0.0, 0.0, 1.0),
    "turn_right": (0.0, 0.0, -1.0),
}
#: the 15 servos in actuator order (upstream layout.JOINT_NAMES)
SERVO_JOINTS = (
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
)

DURATION_S = 900.0
ONSET_RANGE_S = (120, 300)  # whole seconds, both included
AMBIENT_RANGE_C = (18.0, 32.0)  # estimate: indoor room
UNIT_SPREAD = (0.85, 1.15)  # estimate: unit-to-unit factor on friction, C and R_th
ROBOT_PERIOD_S = 0.02  # robotd's control loop, 50 Hz
STOP_AFTER_FALL_S = 1.0


@dataclass(frozen=True)
class SplitPlan:
    name: str
    first_seed: int
    draw_seed: int  # seed of the generator that draws onsets, rooms and units
    healthy_per_scenario: int
    faults_per_kind_per_scenario: int
    severities: dict = field(default_factory=dict)


TUNING = SplitPlan(
    name="tuning", first_seed=1000, draw_seed=31, healthy_per_scenario=8,
    faults_per_kind_per_scenario=4,
    severities={"overload": (100.0, 250.0), "friction": (2.0, 4.0), "jam": (1.0, 4.0),
                "backlash": (6.0, 10.0), "poor_cooling": (1.6, 1.9)},
)
TEST = SplitPlan(
    name="test", first_seed=2000, draw_seed=32, healthy_per_scenario=8,
    faults_per_kind_per_scenario=6,
    severities={"overload": (50.0, 150.0, 200.0, 300.0), "friction": (1.5, 3.0, 5.0),
                "jam": (0.25, 2.0, 5.0), "backlash": (4.0, 8.0, 12.0),
                "poor_cooling": (1.5, 1.75, 2.0)},
)


@dataclass(frozen=True)
class RunSpec:
    """Everything that decides one run. Per-servo tuples follow :data:`SERVO_JOINTS`."""

    run_id: str
    split: str
    scenario: str
    seed: int
    fault: faults.Fault | None
    duration_s: float
    ambient_c: float
    friction_unit: tuple
    capacity_unit: tuple
    resistance_unit: tuple

    def __post_init__(self):
        if self.scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {self.scenario!r}")
        for name in ("friction_unit", "capacity_unit", "resistance_unit"):
            if len(getattr(self, name)) != len(SERVO_JOINTS):
                raise ValueError(f"{name} needs one value per servo")

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id, "split": self.split, "scenario": self.scenario, "seed": self.seed,
            "fault": None if self.fault is None else self.fault.to_dict(),
            "duration_s": self.duration_s, "ambient_c": self.ambient_c,
            "friction_unit": list(self.friction_unit), "capacity_unit": list(self.capacity_unit),
            "resistance_unit": list(self.resistance_unit),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RunSpec":
        return cls(
            run_id=data["run_id"], split=data["split"], scenario=data["scenario"], seed=int(data["seed"]),
            fault=None if data["fault"] is None else faults.Fault.from_dict(data["fault"]),
            duration_s=float(data["duration_s"]), ambient_c=float(data["ambient_c"]),
            friction_unit=tuple(data["friction_unit"]), capacity_unit=tuple(data["capacity_unit"]),
            resistance_unit=tuple(data["resistance_unit"]),
        )


def _plan_runs(plan: SplitPlan) -> list[RunSpec]:
    rng = np.random.default_rng(plan.draw_seed)
    per_kind_total = plan.faults_per_kind_per_scenario * len(SCENARIOS)
    reps = -(-per_kind_total // len(faults.LEG_JOINTS))
    joints = {
        kind: [str(j) for _ in range(reps) for j in rng.permutation(faults.LEG_JOINTS)]
        for kind in faults.KINDS
    }
    used = {kind: 0 for kind in faults.KINDS}
    runs = []

    def unit():
        return tuple(round(float(v), 3) for v in rng.uniform(*UNIT_SPREAD, len(SERVO_JOINTS)))

    for s_index, scenario in enumerate(SCENARIOS):
        kinds = [None] * plan.healthy_per_scenario + [
            kind for kind in faults.KINDS for _ in range(plan.faults_per_kind_per_scenario)
        ]
        for kind in kinds:
            index = len(runs)
            ambient = round(float(rng.uniform(*AMBIENT_RANGE_C)), 1)
            friction, capacity, resistance = unit(), unit(), unit()
            fault = None
            if kind is not None:
                onset = float(rng.integers(ONSET_RANGE_S[0], ONSET_RANGE_S[1] + 1))
                k = used[kind]
                used[kind] += 1
                severities = plan.severities[kind]
                severity = severities[(k + s_index) % len(severities)]
                joint = None if kind == "overload" else joints[kind][k]
                fault = faults.Fault(kind, joint, float(severity), onset)
            runs.append(RunSpec(
                run_id=f"{plan.name}-{index:03d}-{scenario}-{kind or 'healthy'}",
                split=plan.name, scenario=scenario, seed=plan.first_seed + index, fault=fault,
                duration_s=DURATION_S, ambient_c=ambient, friction_unit=friction,
                capacity_unit=capacity, resistance_unit=resistance,
            ))
    return runs


def make_split() -> list[RunSpec]:
    """Every run of M3, tuning first, then test. Deterministic."""
    return _plan_runs(TUNING) + _plan_runs(TEST)


def save_split(path, specs) -> Path:
    """Write the split as JSON. An existing split is never overwritten."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"{path} exists: the split is fixed once written")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "made_by": "scripts/m3_make_split.py",
        "design": "docs/m3_design.md",
        "runs": [spec.to_dict() for spec in specs],
    }
    path.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8", newline="\n")
    return path


def load_split(path) -> list[RunSpec]:
    body = json.loads(Path(path).read_text(encoding="utf-8"))
    return [RunSpec.from_dict(run) for run in body["runs"]]


# ---------------------------------------------------------------- truth of the thermal node


def true_thermal_params(spec: RunSpec) -> list[thermal.ThermalParams]:
    """The run's own thermal node of each servo (nominal C and R_th times the unit's draws)."""
    nominal = thermal.ThermalParams(ambient_c=spec.ambient_c)
    return [nominal.scaled(capacity=c, resistance=r)
            for c, r in zip(spec.capacity_unit, spec.resistance_unit)]


def true_temperatures(spec: RunSpec, heat_w) -> np.ndarray:
    """True servo temperatures [degC] at every whole second, from a cold start.

    ``heat_w`` holds the mean heat of each second, one column per servo. The result has
    one row more (the temperature at 0 s, 1 s, ...). A poorly cooled servo's R_th changes
    at its onset.
    """
    heat_w = np.asarray(heat_w, dtype=float)
    seconds = heat_w.shape[0]
    temps = np.empty((seconds + 1, heat_w.shape[1]))
    factor = np.ones(heat_w.shape[1]) if spec.fault is None else spec.fault.resistance_factor(SERVO_JOINTS)
    onset = seconds if spec.fault is None else min(int(spec.fault.onset_s), seconds)
    for j, params in enumerate(true_thermal_params(spec)):
        temps[:onset + 1, j] = thermal.simulate(heat_w[:onset, j], 1.0, params)
        if onset < seconds:
            after = params.scaled(resistance=factor[j])
            temps[onset:, j] = thermal.simulate(heat_w[onset:, j], 1.0, after, start_c=temps[onset, j])
    return temps


# ---------------------------------------------------------------- simulation


def fall_time(t, trunk_up_z, limit_deg: float = gait.FALL_TILT_DEG):
    """Time of the first sample whose trunk tilt is past ``limit_deg``, else ``None``."""
    tilt = np.degrees(np.arccos(np.clip(np.asarray(trunk_up_z, dtype=float), -1.0, 1.0)))
    past = np.flatnonzero(tilt > limit_deg)
    return None if past.size == 0 else float(np.asarray(t)[past[0]])


def supply_current(torque, dq, kt, resistance, vin: float, drop_gain: float, vin_min: float):
    """Supply current [A] of every servo and the supply voltage [V], step by step.

    BAM sags the supply by ``drop_gain`` times the summed |motor torque| of the step before,
    never below ``vin_min``; the servo draws ``V_terminal * I_phase / V_supply`` from it.
    """
    torque = np.asarray(torque, dtype=float)
    load = np.concatenate([[0.0], np.abs(torque).sum(axis=1)[:-1]])
    supply_v = np.maximum(vin - drop_gain * load, vin_min)
    phase = motor.phase_current(torque, kt)
    volts = motor.terminal_voltage(phase, resistance, kt, dq)
    return motor.supply_current(phase, volts, supply_v[:, None]), supply_v


_ARRAYS = ("t", "q", "dq", "q_target", "supply_a", "vin", "heat_w", "trunk_up_z")


@dataclass
class Recording:
    """One simulated run as the robot would log it, plus the true heat of every second."""

    spec: RunSpec
    joint_names: tuple
    t: np.ndarray  # [s] 50 Hz sample times
    q: np.ndarray  # [rad]
    dq: np.ndarray  # [rad/s]
    q_target: np.ndarray  # [rad] commanded, before the command delay
    supply_a: np.ndarray  # [A] signed supply current
    vin: np.ndarray  # [V] supply voltage after the load sag
    heat_w: np.ndarray  # [W] true heat (copper + friction), mean of each whole second
    trunk_up_z: np.ndarray  # vertical component of the trunk z axis (for the fall time only)
    fell_at_s: float | None
    meta: dict

    def save(self, path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        header = {"spec": self.spec.to_dict(), "joint_names": list(self.joint_names),
                  "fell_at_s": self.fell_at_s, "meta": self.meta}
        np.savez_compressed(path, header=json.dumps(header),
                            **{name: getattr(self, name) for name in _ARRAYS})
        return path

    @classmethod
    def load(cls, path) -> "Recording":
        with np.load(path) as stored:
            header = json.loads(str(stored["header"]))
            arrays = {name: stored[name] for name in _ARRAYS}
        return cls(spec=RunSpec.from_dict(header["spec"]), joint_names=tuple(header["joint_names"]),
                   fell_at_s=header["fell_at_s"], meta=header["meta"], **arrays)


def single_thread_onnx() -> None:
    """Make every ONNX session of this process use one thread.

    Upstream's ``PolicyInference`` opens its sessions with the default thread pool; ten
    of those in ten worker processes fight over the cores and run about three times
    slower than one thread each.
    """
    import onnxruntime as ort

    base = ort.InferenceSession
    if getattr(base, "_one_thread", False):
        return

    class OneThreadSession(base):
        _one_thread = True

        def __init__(self, path, sess_options=None, **kwargs):
            options = sess_options or ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            super().__init__(path, sess_options=options, **kwargs)

    ort.InferenceSession = OneThreadSession


def scenario_of(spec: RunSpec, policy_path=None):
    """The :class:`sim_runner.Scenario` that simulates ``spec`` (fault not included)."""
    from . import policies
    from . import sim_runner as sr

    friction = dict(zip(SERVO_JOINTS, spec.friction_unit))
    if spec.scenario == "squat":
        return sr.Scenario(name=spec.run_id, duration_s=spec.duration_s, squat=True,
                           friction_scale=friction, command_delay=True, seed=spec.seed)
    policy = str(policy_path or policies.policy_path("velstand.onnx"))
    return sr.Scenario(name=spec.run_id, duration_s=spec.duration_s, policy=policy,
                       command=COMMANDS[spec.scenario], friction_scale=friction,
                       command_delay=True, seed=spec.seed)


def simulate(spec: RunSpec, policy_path=None) -> Recording:
    """Simulate one run: healthy until onset, then with its fault, until the end or a fall."""
    from . import sim_runner as sr

    scenario = scenario_of(spec, policy_path)
    session = sr.Session(scenario)
    if session.joint_names != SERVO_JOINTS:
        raise RuntimeError(f"the model's servos {session.joint_names} are not {SERVO_JOINTS}")
    dt = scenario.timestep
    per_sample = round(ROBOT_PERIOD_S / dt)
    per_second = round(1.0 / dt)
    steps = round(spec.duration_s / dt)
    fault = spec.fault
    onset_step = round(fault.onset_s / dt) if fault is not None and fault.changes_physics else None
    vin_min = float(session.meta()["vin_min"])
    drop_gain = scenario.vin_drop_gain

    samples = {name: [] for name in ("t", "q", "dq", "q_target", "supply_a", "vin", "trunk_up_z")}
    heat_bins, heat_sum = [], np.zeros(len(SERVO_JOINTS))
    previous = np.zeros(len(SERVO_JOINTS))
    fell_at, stop_step = None, steps
    for step in range(steps):
        if step == onset_step:
            fault.apply(session)
        record = session.step()
        torque = record["torque"]
        if step % per_sample == 0:
            supply_v = max(scenario.vin - drop_gain * float(np.abs(previous).sum()), vin_min)
            phase = motor.phase_current(torque, session.kt)
            volts = motor.terminal_voltage(phase, session.resistance, session.kt, record["dq"])
            samples["t"].append(record["t"])
            samples["q"].append(record["q"])
            samples["dq"].append(record["dq"])
            samples["q_target"].append(record["q_target"])
            samples["supply_a"].append(motor.supply_current(phase, volts, supply_v))
            samples["vin"].append(supply_v)
            samples["trunk_up_z"].append(record["trunk_up"][2])
            if fell_at is None and fall_time([record["t"]], [record["trunk_up"][2]]) is not None:
                fell_at = float(record["t"])
                stop_step = min(steps, step + round(STOP_AFTER_FALL_S / dt))
        heat_sum += record["copper_w"] + record["friction_w"]
        if (step + 1) % per_second == 0:
            heat_bins.append(heat_sum / per_second)
            heat_sum = np.zeros(len(SERVO_JOINTS))
        previous = torque
        if step + 1 >= stop_step:
            break

    seconds = len(heat_bins)
    keep = seconds * per_second // per_sample  # whole seconds only
    arrays = {name: np.asarray(values[:keep], dtype=np.float32) for name, values in samples.items()}
    arrays["t"] = np.asarray(samples["t"][:keep], dtype=np.float64)
    return Recording(
        spec=spec, joint_names=session.joint_names,
        heat_w=np.asarray(heat_bins, dtype=np.float32).reshape(seconds, len(SERVO_JOINTS)),
        fell_at_s=fell_at, meta={**session.meta(), "recorded_hz": 1.0 / ROBOT_PERIOD_S},
        **arrays,
    )
