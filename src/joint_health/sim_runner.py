"""Headless Microduck simulation on the upstream BAM actuator path.

The robot model, the BAM servo models and the motor conversion all come from
the pinned ``microduck_rl`` clone (``scripts/infer_policy.py``,
``load_mujoco_with_bam``). Nothing of it is copied here.

A run is driven one of two ways:

- open loop, as the probe of PLAN.md section 3: a virtual gantry keeps the
  trunk upright without carrying weight, and the joints hold the home pose or
  follow the open-loop squat;
- by an upstream ONNX policy (M1), exactly as ``infer_policy.py`` runs one:
  ``PolicyInference`` at 50 Hz over 5 ms physics steps, no gantry.

Either way the recorder keeps motor torque, joint friction, contacts and the
trunk pose at every physics step. The upstream BAM command delay (3 to 6
physics steps, as in training) can sit in front of the motors in both modes;
the policies need it to walk.
"""

from __future__ import annotations

import contextlib
import importlib.metadata
import importlib.util
import io
import json
import os
import subprocess
import sys
import types
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import motor, policies

# Where the pinned microduck_rl clone lives. It stays outside this repository.
UPSTREAM_ENV = "MICRODUCK_RL_DIR"
UPSTREAM_COMMIT = "5cb94acc14fdaeca0e0e2b20e076b18761db0aaf"
SCENE = "src/mjlab_microduck/robot/microduck/scene_backlash.xml"

# Trunk height at which upstream places a duck before it starts
# (HOME_TRUNK_Z in body_server.py, and main() of infer_policy.py).
HOME_TRUNK_Z = 0.125  # m

# The BAM parameters that are friction magnitudes. The Stribeck shape
# (dtheta_stribeck, alpha) is not a magnitude and is never scaled.
FRICTION_PREFIXES = ("friction_", "load_friction_")

# Virtual gantry of the probe (PLAN.md section 8, M0).
GANTRY_KP = 60.0  # N/m, horizontal position
GANTRY_KD = 6.0  # N s/m, horizontal velocity
GANTRY_TILT_KP = 2.0  # N m per unit of sin(tilt)
GANTRY_TILT_KD = 0.05  # N m s/rad

SQUAT_AMPLITUDE = 0.1  # rad; k goes from 0 to 2 * amplitude
SQUAT_FREQUENCY_HZ = 1.0

# Policies run at 50 Hz (infer_policy.py: decimation 4 over 5 ms steps).
POLICY_PERIOD_S = 0.02

WORLD_UP = np.array([0.0, 0.0, 1.0])

# Offsets in units of k for the left leg; the right leg is mirrored.
_SQUAT_GAINS = {"hip_pitch": -1.0, "knee": 2.0, "ankle": -1.0}


def squat_offsets(t, joint_names, amplitude=SQUAT_AMPLITUDE, frequency_hz=SQUAT_FREQUENCY_HZ):
    """Joint offsets [rad] from the home pose for the open-loop squat at time ``t``.

    ``k = amplitude * (1 - cos(2*pi*f*t))``; left hip pitch ``-k``, left knee
    ``+2k``, left ankle ``-k``, and the opposite signs on the right leg.
    """
    k = amplitude * (1.0 - np.cos(2.0 * np.pi * frequency_hz * t))
    offsets = np.zeros(len(joint_names))
    for i, name in enumerate(joint_names):
        side, _, part = name.partition("_")
        gain = _SQUAT_GAINS.get(part)
        if gain is None or side not in ("left", "right"):
            continue
        offsets[i] = gain * k if side == "left" else -gain * k
    return offsets


def gantry_wrench(position_xy, velocity_xy, up, omega):
    """Force and torque [N, N m] of the virtual gantry on the trunk, world frame.

    The force is horizontal only, so the gantry never carries weight. The
    torque turns the trunk ``up`` axis back to the world vertical and damps the
    angular velocity ``omega``.
    """
    force = np.zeros(3)
    force[:2] = -GANTRY_KP * np.asarray(position_xy) - GANTRY_KD * np.asarray(velocity_xy)
    torque = GANTRY_TILT_KP * np.cross(up, WORLD_UP) - GANTRY_TILT_KD * np.asarray(omega)
    return force, torque


def window_mean(t, values, t_start, t_end):
    """Mean of ``values`` over the samples with ``t_start <= t < t_end``."""
    t = np.asarray(t)
    inside = (t >= t_start) & (t < t_end)
    if not inside.any():
        raise ValueError(f"no samples between {t_start} s and {t_end} s")
    return np.asarray(values)[inside].mean(axis=0)


def travel_per_cycle(t, values, period_s, t_start, t_end):
    """Peak-to-peak travel of ``values`` inside each full cycle of ``period_s``.

    Cycles start at ``t_start``; one that does not fit before ``t_end`` is left
    out. Returns ``(starts, travel)``, one entry per cycle. Travel over a whole
    window would count slow drift as motion; travel inside one cycle does not.
    """
    t, values = np.asarray(t), np.asarray(values)
    count = int(np.floor((t_end - t_start) / period_s + 1e-9))
    starts = t_start + period_s * np.arange(count)
    travel = np.zeros(count)
    for i, start in enumerate(starts):
        inside = (t >= start) & (t < start + period_s)
        if not inside.any():
            raise ValueError(f"no samples between {start} s and {start + period_s} s")
        travel[i] = np.ptp(values[inside])
    return starts, travel


def stall_time(starts, travel, threshold):
    """Start of the first cycle from which ``travel`` stays below ``threshold``, else ``None``."""
    moving = np.flatnonzero(np.asarray(travel) >= threshold)
    first_stalled = 0 if moving.size == 0 else int(moving[-1]) + 1
    if first_stalled >= len(starts):
        return None
    return float(np.asarray(starts)[first_stalled])


def upstream_dir() -> Path:
    """Path of the pinned ``microduck_rl`` clone.

    Taken from the ``MICRODUCK_RL_DIR`` environment variable, else
    ``../upstream/microduck_rl`` next to this repository.
    """
    configured = os.environ.get(UPSTREAM_ENV)
    root = (
        Path(configured)
        if configured
        else Path(__file__).resolve().parents[3] / "upstream" / "microduck_rl"
    )
    if not (root / "scripts" / "infer_policy.py").is_file():
        raise FileNotFoundError(
            f"microduck_rl clone not found at {root}: clone pollen-robotics/microduck_rl at "
            f"commit {UPSTREAM_COMMIT[:7]} there, or set {UPSTREAM_ENV}"
        )
    return root


@lru_cache(maxsize=1)
def upstream_module():
    """Import upstream ``scripts/infer_policy.py`` as a module, unchanged."""
    root = upstream_dir()
    if sys.platform == "win32":
        # The script imports termios and tty for its keyboard reader, which a
        # headless run never starts. Neither exists on Windows, so empty
        # stand-ins let the import pass.
        for name in ("termios", "tty"):
            sys.modules.setdefault(name, types.ModuleType(name))
    source = str(root / "src")
    if source not in sys.path:
        sys.path.insert(0, source)  # for mjlab_microduck.bam_servos
    spec = importlib.util.spec_from_file_location(
        "microduck_rl_infer_policy", root / "scripts" / "infer_policy.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git_commit(path: Path) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return done.stdout.strip()


@dataclass(frozen=True)
class Scenario:
    """One headless run. Defaults are the probe settings of PLAN.md section 8."""

    name: str
    duration_s: float = 22.0
    squat: bool = False
    #: joint name -> factor on every BAM friction magnitude of that joint
    friction_scale: dict = field(default_factory=dict)
    #: point mass added at the trunk centre of mass [kg]
    trunk_extra_mass_kg: float = 0.0
    vin: float = 7.4  # V, supply voltage
    vin_drop_gain: float = 0.1  # V per Nm of summed |motor torque|
    timestep: float = 0.005  # s, the step the BAM fit and the policies use
    #: path of an ONNX policy that drives the joints; None runs open loop on the gantry
    policy: str | None = None
    #: (vx [m/s], vy [m/s], wz [rad/s]) fed to the policy, in the trunk frame
    command: tuple = (0.0, 0.0, 0.0)
    #: put upstream's BAM command delay (3 to 6 physics steps) in front of the motors
    command_delay: bool = False
    #: seed of the command delay draws, the only random part of a run
    seed: int = 0


_ARRAYS = (
    "t", "q", "dq", "q_target", "torque", "copper_w", "friction_w",
    "trunk_pos", "trunk_quat", "trunk_up", "ground_force_z", "foot_force_z",
    "gantry_force", "gantry_torque", "kt", "resistance",
)
#: collision geoms of the two feet in the upstream model, left then right
FOOT_GEOMS = ("left_foot_collision", "right_foot_collision")


@dataclass
class RunResult:
    """Signals of one run. Per-joint arrays have one column per joint, in ``joint_names`` order."""

    scenario: Scenario
    joint_names: tuple
    t: np.ndarray  # [s] time at the start of each step
    q: np.ndarray  # [rad] joint angle at the start of the step
    dq: np.ndarray  # [rad/s] joint velocity at the start of the step
    q_target: np.ndarray  # [rad] commanded joint angle, before any command delay
    torque: np.ndarray  # [Nm] BAM motor torque applied during the step
    copper_w: np.ndarray  # [W] winding heat, I_phase^2 * R
    friction_w: np.ndarray  # [W] heat dissipated by joint friction during the step
    trunk_pos: np.ndarray  # [m] trunk position, world frame
    trunk_quat: np.ndarray  # trunk orientation (w, x, y, z), world frame
    trunk_up: np.ndarray  # trunk z axis in the world frame
    ground_force_z: np.ndarray  # [N] vertical force of all contacts on the robot
    foot_force_z: np.ndarray  # [N] vertical floor force on the left and right foot
    gantry_force: np.ndarray  # [N] gantry force on the trunk, world frame
    gantry_torque: np.ndarray  # [N m] gantry torque on the trunk, world frame
    kt: np.ndarray  # [Nm/A] per joint, BAM effective value
    resistance: np.ndarray  # [ohm] per joint, BAM effective value
    total_mass_kg: float
    motor_params: dict  # every BAM parameter as a per-joint array, after scaling
    meta: dict

    @property
    def friction_params(self) -> dict:
        """The BAM friction magnitudes, a subset of :attr:`motor_params`."""
        return {k: v for k, v in self.motor_params.items() if k.startswith(FRICTION_PREFIXES)}

    def save(self, path) -> Path:
        """Write the run as one compressed ``.npz`` file and return its path.

        ``.npz`` is added to a name that does not end in it, as numpy does.
        """
        path = Path(path)
        if path.suffix != ".npz":
            path = path.with_name(path.name + ".npz")
        path.parent.mkdir(parents=True, exist_ok=True)
        header = {
            "scenario": asdict(self.scenario),
            "joint_names": list(self.joint_names),
            "total_mass_kg": self.total_mass_kg,
            "meta": self.meta,
        }
        arrays = {name: getattr(self, name) for name in _ARRAYS}
        arrays.update({f"param__{k}": v for k, v in self.motor_params.items()})
        np.savez_compressed(path, header=json.dumps(header), **arrays)
        return path

    @classmethod
    def load(cls, path) -> "RunResult":
        with np.load(path) as stored:
            header = json.loads(str(stored["header"]))
            arrays = {name: stored[name] for name in _ARRAYS}
            params = {
                key.removeprefix("param__"): stored[key]
                for key in stored.files if key.startswith("param__")
            }
        scenario = dict(header["scenario"])
        scenario["command"] = tuple(scenario["command"])  # JSON keeps it as a list
        return cls(
            scenario=Scenario(**scenario),
            joint_names=tuple(header["joint_names"]),
            total_mass_kg=header["total_mass_kg"],
            motor_params=params,
            meta=header["meta"],
            **arrays,
        )


def _policy_layout(path: str, joint_names) -> dict:
    """Observation, action and command widths of an ONNX policy, checked against the model.

    Observations are 6 (IMU) + 3 per driven joint (position, velocity, last
    action) + the command block: 3 (legacy twist) or 13 (twist, head pose,
    body pose), + 1 mouth command for a policy that drives the mouth itself.
    """
    import onnxruntime as ort

    session = ort.InferenceSession(str(path))
    obs_len = int(session.get_inputs()[0].shape[-1])
    action_len = int(session.get_outputs()[0].shape[-1])
    mouth = int(action_len == len(joint_names) and "mouth" in joint_names)
    command_len = obs_len - 6 - 3 * action_len - mouth
    if command_len not in (3, 13):
        raise ValueError(
            f"{Path(path).name}: {obs_len} observations and {action_len} actions match no "
            f"known layout for a model with {len(joint_names)} servos"
        )
    return {"obs_len": obs_len, "action_len": action_len, "command_len": command_len}


def _policy_steps(scenario: Scenario) -> int:
    """Physics steps per policy step."""
    steps = round(POLICY_PERIOD_S / scenario.timestep)
    if steps < 1 or abs(steps * scenario.timestep - POLICY_PERIOD_S) > 1e-9:
        raise ValueError(
            f"the step of {scenario.timestep} s does not divide the policy period of "
            f"{POLICY_PERIOD_S} s"
        )
    return steps


def run(scenario: Scenario) -> RunResult:
    """Simulate ``scenario`` headless and record motor torque, heat and trunk motion."""
    import mujoco

    if scenario.policy and scenario.squat:
        raise ValueError("a policy run cannot follow the open-loop squat as well")
    decimation = _policy_steps(scenario) if scenario.policy else 1

    upstream = upstream_module()
    root = upstream_dir()
    drop_gain = scenario.vin_drop_gain if scenario.vin_drop_gain > 0 else None
    with contextlib.redirect_stdout(io.StringIO()):  # upstream prints a banner
        bam_model = upstream.load_bam_model(
            upstream.BAM_KP_FW, scenario.vin, upstream.BAM_MAX_CURRENT
        )
        # the production servo mix, upstream's default (passed on so the meta records it)
        servo_overrides = upstream.BAM_PER_JOINT_MOTORS
        model, data, ctrl, _ = upstream.load_mujoco_with_bam(
            str(root / SCENE), bam_model, scenario.timestep, drop_gain, upstream.BAM_VIN_MIN,
            per_joint_motors=servo_overrides,
        )
    joint_names = tuple(model.joint(int(j)).name for j in ctrl.joint_indexes)
    acts, dofs = ctrl.act_indexes, ctrl.dof_indexes
    bam_params = ctrl.model.get_parameters()

    for joint, scale in scenario.friction_scale.items():
        if joint not in joint_names:
            raise ValueError(f"unknown joint {joint!r} in friction_scale")
        index = joint_names.index(joint)
        for key, parameter in bam_params.items():
            if key.startswith(FRICTION_PREFIXES):
                parameter.value[index] *= scale

    trunk = model.body("trunk_base").id
    if scenario.trunk_extra_mass_kg:
        model.body_mass[trunk] += scenario.trunk_extra_mass_kg
        mujoco.mj_setConst(model, data)

    free = model.joint("trunk_base_freejoint")
    qadr, vadr = int(free.qposadr[0]), int(free.dofadr[0])
    home = np.array([upstream.DEFAULT_POSE_BY_NAME[name] for name in joint_names])
    policy = layout = None
    if scenario.policy:
        # PolicyInference addresses actuators by index and BAM joints by its own
        # order; the two must agree for a target to reach the right servo.
        if list(acts) != list(range(model.nu)):
            raise RuntimeError("the BAM joints are not in actuator order")
        layout = _policy_layout(scenario.policy, joint_names)
        with contextlib.redirect_stdout(io.StringIO()):  # upstream prints what it loads
            policy = upstream.PolicyInference(
                model, data, bam_ctrl=ctrl, walking_onnx_path=str(scenario.policy),
                use_projected_gravity=True, new_cmd_obs=layout["command_len"] == 13,
            )
            # infer_policy.py's default: the daemon's idle mouth, held by a policy without one
            policy.set_mouth(upstream.MOUTH_CLOSED)
            policy.set_vel_cmd(*scenario.command)
        home = np.asarray(policy.full_targets(policy.default_pose), dtype=float)

    mujoco.mj_resetData(model, data)
    data.qpos[qadr:qadr + 3] = (0.0, 0.0, HOME_TRUNK_Z)
    data.qpos[qadr + 3:qadr + 7] = (1.0, 0.0, 0.0, 0.0)
    data.qpos[ctrl.qpos_indexes] = home
    mujoco.mj_forward(model, data)
    ctrl.reset(data.qpos)

    delay = None
    if scenario.command_delay:
        delay = upstream.BamCommandDelay(
            upstream.BAM_DELAY_MIN_LAG, upstream.BAM_DELAY_MAX_LAG, seed=scenario.seed
        )
        delay.reset(home)
    if policy is not None:
        policy.bam_delay = delay
        policy.set_position_targets(policy.default_pose)
        observed = policy.get_observations().size
        if observed != layout["obs_len"]:
            raise RuntimeError(f"the policy reads {layout['obs_len']} observations, the model gives {observed}")

    kt = np.array(bam_params["kt"].value, dtype=float)
    resistance = np.array(bam_params["R"].value, dtype=float)
    friction_dof = mujoco.mjtConstraint.mjCNSTR_FRICTION_DOF.value
    steps = int(round(scenario.duration_s / scenario.timestep))
    joints = len(joint_names)
    t = np.zeros(steps)
    q, dq, q_target, torque, friction_w = (np.zeros((steps, joints)) for _ in range(5))
    trunk_pos, trunk_up, gantry_force, gantry_torque = (np.zeros((steps, 3)) for _ in range(4))
    trunk_quat = np.zeros((steps, 4))
    ground_force_z = np.zeros(steps)
    foot_force_z = np.zeros((steps, len(FOOT_GEOMS)))
    foot_column = {model.geom(name).id: i for i, name in enumerate(FOOT_GEOMS)}
    contact_force = np.zeros(6)
    rotation = np.zeros(9)
    coulomb = np.zeros(model.nv)

    no_wrench = np.zeros(3)
    for step in range(steps):
        if policy is not None:
            if step % decimation == 0:
                policy.apply_action(policy.infer())  # new target into the delay, or the motors
            target = np.array(delay.command if delay is not None else ctrl.q_target, dtype=float)
        else:
            target = home + squat_offsets(data.time, joint_names) if scenario.squat else home
            if delay is not None:
                delay.command = np.array(target, dtype=float)
            else:
                ctrl.q_target[:] = target
        if delay is not None:
            delay.apply(ctrl)  # the motors get the target of 3 to 6 steps ago

        mujoco.mju_quat2Mat(rotation, data.qpos[qadr + 3:qadr + 7])
        frame = rotation.reshape(3, 3)
        if policy is None:
            # A free joint stores its angular velocity in the body frame.
            omega = frame @ data.qvel[vadr + 3:vadr + 6]
            force, moment = gantry_wrench(
                data.qpos[qadr:qadr + 2], data.qvel[vadr:vadr + 2], frame[:, 2], omega
            )
            data.xfrc_applied[trunk, :3] = force
            data.xfrc_applied[trunk, 3:] = moment
        else:
            force = moment = no_wrench  # the policy balances the duck on its own

        ctrl.update()  # BAM: motor torque into data.ctrl, friction budget into the model

        # Nominal time, not data.time: the simulator adds the step up, so its
        # clock is a few 1e-14 s off the multiples that windows are cut at.
        t[step] = step * scenario.timestep
        q[step] = data.qpos[ctrl.qpos_indexes]
        dq[step] = data.qvel[dofs]
        q_target[step] = target
        torque[step] = data.ctrl[acts]
        trunk_pos[step] = data.qpos[qadr:qadr + 3]
        trunk_quat[step] = data.qpos[qadr + 3:qadr + 7]
        trunk_up[step] = frame[:, 2]
        gantry_force[step] = force
        gantry_torque[step] = moment

        mujoco.mj_step(model, data)

        # Joint friction of the step just taken: the Coulomb part is the
        # friction-loss constraint force, the viscous part is the joint
        # damping. Both act over the displacement dt * v_new of the
        # semi-implicit Euler step, so v_new is the velocity that gives their work.
        rows = data.efc_type == friction_dof
        coulomb[:] = 0.0
        coulomb[data.efc_id[rows]] = data.efc_force[rows]
        velocity = data.qvel[dofs]
        friction_torque = coulomb[dofs] - model.dof_damping[dofs] * velocity
        friction_w[step] = motor.friction_loss(friction_torque, velocity)
        # Constraint force on the root translation is the sum of all contact
        # forces on the robot: internal constraints cancel there.
        ground_force_z[step] = data.qfrc_constraint[vadr + 2]
        for index in range(data.ncon):
            contact = data.contact[index]
            on_first = model.geom_bodyid[contact.geom2] == 0  # the other geom is the world
            if not on_first and model.geom_bodyid[contact.geom1] != 0:
                continue  # robot against robot
            column = foot_column.get(int(contact.geom1 if on_first else contact.geom2))
            if column is None:
                continue
            mujoco.mj_contactForce(model, data, index, contact_force)
            # Rows of contact.frame are the contact axes in world coordinates;
            # the force acts on geom2, and with the opposite sign on geom1.
            vertical = contact.frame[2] * contact_force[0] + contact.frame[5] * contact_force[1] \
                + contact.frame[8] * contact_force[2]
            foot_force_z[step, column] += -vertical if on_first else vertical

    current = motor.phase_current(torque, kt)
    meta = {
        "mujoco": mujoco.__version__,
        "numpy": np.__version__,
        "bam": importlib.metadata.version("better-actuator-models"),
        "microduck_rl_commit": _git_commit(root),
        "scene": SCENE,
        "bam_model": upstream.BAM_MODEL,
        "servo_overrides": [[pattern, motor_name] for pattern, motor_name in servo_overrides],
        "kp_fw": float(upstream.BAM_KP_FW),
        "vin_min": float(upstream.BAM_VIN_MIN),
        "command_delay": None if delay is None else {
            "min_steps": int(upstream.BAM_DELAY_MIN_LAG),
            "max_steps": int(upstream.BAM_DELAY_MAX_LAG),
            "seed": scenario.seed,
        },
        "gantry": None if policy is not None else {
            "kp": GANTRY_KP, "kd": GANTRY_KD,
            "tilt_kp": GANTRY_TILT_KP, "tilt_kd": GANTRY_TILT_KD,
        },
        "policy": None if policy is None else {
            "file": Path(scenario.policy).name,
            "sha256": policies.sha256(scenario.policy),
            **layout,
            "mouth_target_rad": float(policy.mouth_target),
        },
    }
    return RunResult(
        scenario=scenario,
        joint_names=joint_names,
        t=t, q=q, dq=dq, q_target=q_target, torque=torque,
        copper_w=motor.copper_loss(current, resistance),
        friction_w=friction_w,
        trunk_pos=trunk_pos, trunk_quat=trunk_quat, trunk_up=trunk_up,
        ground_force_z=ground_force_z, foot_force_z=foot_force_z,
        gantry_force=gantry_force, gantry_torque=gantry_torque,
        kt=kt, resistance=resistance,
        total_mass_kg=float(model.body_mass.sum()),
        motor_params={k: np.array(p.value, dtype=float) for k, p in bam_params.items()},
        meta=meta,
    )


def mean_heat(result: RunResult, t_start: float, t_end: float) -> dict:
    """Mean heat [W] per joint over ``t_start <= t < t_end``, split by source."""
    copper = window_mean(result.t, result.copper_w, t_start, t_end)
    friction = window_mean(result.t, result.friction_w, t_start, t_end)
    return {
        name: {
            "copper_w": float(copper[i]),
            "friction_w": float(friction[i]),
            "total_w": float(copper[i] + friction[i]),
        }
        for i, name in enumerate(result.joint_names)
    }


def off_foot_share(result: RunResult, t_start: float, t_end: float) -> float:
    """Share of the vertical ground force that parts other than the feet take.

    Zero while the duck stands on its feet only. It is above zero when a shank,
    the trunk or the head rests on the floor, and then the leg servos no longer
    carry the whole robot.
    """
    ground = window_mean(result.t, result.ground_force_z, t_start, t_end)
    feet = window_mean(result.t, result.foot_force_z.sum(axis=1), t_start, t_end)
    return float(1.0 - feet / ground)
