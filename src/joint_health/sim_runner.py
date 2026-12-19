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

# A hard joint stop (the jam of M3) uses the contact settings of upstream's backlash
# class (robot_groundcontact_backlash.xml): the stiffest stable limit at a 5 ms step.
STOP_SOLREF = (0.01, 1.0)
STOP_SOLIMP = (0.95, 0.999, 0.0001, 0.5, 2.0)
BACKLASH_PREFIX = "passive_"
BACKLASH_SUFFIX = "_backlash"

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


#: what :meth:`Session.step` records, all but ``copper_w`` in :data:`_ARRAYS` order
_STEP_KEYS = (
    "t", "q", "dq", "q_target", "torque", "friction_w", "trunk_pos", "trunk_quat", "trunk_up",
    "ground_force_z", "foot_force_z", "gantry_force", "gantry_torque",
)


class Session:
    """One simulation of ``scenario``, advanced one physics step at a time.

    :func:`run` drives a session to the end of the scenario; the live server
    (``joint_health.live``) drives one by wall time and changes the command, the
    friction of a joint or the trunk mass while it runs. Both get the same
    numbers for the same inputs, step for step.
    """

    def __init__(self, scenario: Scenario):
        import mujoco

        self._mujoco = mujoco
        if scenario.policy and scenario.squat:
            raise ValueError("a policy run cannot follow the open-loop squat as well")
        self.scenario = scenario
        self.decimation = _policy_steps(scenario) if scenario.policy else 1

        upstream = upstream_module()
        self._upstream = upstream
        self._root = upstream_dir()
        drop_gain = scenario.vin_drop_gain if scenario.vin_drop_gain > 0 else None
        with contextlib.redirect_stdout(io.StringIO()):  # upstream prints a banner
            bam_model = upstream.load_bam_model(
                upstream.BAM_KP_FW, scenario.vin, upstream.BAM_MAX_CURRENT
            )
            # the production servo mix, upstream's default (passed on so the meta records it)
            self.servo_overrides = upstream.BAM_PER_JOINT_MOTORS
            model, data, ctrl, _ = upstream.load_mujoco_with_bam(
                str(self._root / SCENE), bam_model, scenario.timestep, drop_gain,
                upstream.BAM_VIN_MIN, per_joint_motors=self.servo_overrides,
            )
        self.model, self.data, self.ctrl = model, data, ctrl
        self.joint_names = tuple(model.joint(int(j)).name for j in ctrl.joint_indexes)
        self._acts, self._dofs = ctrl.act_indexes, ctrl.dof_indexes
        self._bam_params = ctrl.model.get_parameters()
        # The fitted friction magnitudes. A scale is always applied to these, so
        # setting the same scale twice does not compound (upstream AGENTS.md: BAM
        # friction that grew in place every step once broke training).
        self._friction_fit = {
            key: np.array(parameter.value, dtype=float)
            for key, parameter in self._bam_params.items() if key.startswith(FRICTION_PREFIXES)
        }
        self.friction_scale = {name: 1.0 for name in self.joint_names}
        for joint, scale in scenario.friction_scale.items():
            self.set_friction_scale(joint, scale)

        self.trunk = model.body("trunk_base").id
        self._trunk_mass = float(model.body_mass[self.trunk])
        self.extra_mass_kg = 0.0
        if scenario.trunk_extra_mass_kg:
            model.body_mass[self.trunk] += scenario.trunk_extra_mass_kg
            mujoco.mj_setConst(model, data)
            self.extra_mass_kg = float(scenario.trunk_extra_mass_kg)

        free = model.joint("trunk_base_freejoint")
        self._qadr, self._vadr = int(free.qposadr[0]), int(free.dofadr[0])
        self.home = np.array([upstream.DEFAULT_POSE_BY_NAME[name] for name in self.joint_names])
        self.policy = self.layout = None
        if scenario.policy:
            # PolicyInference addresses actuators by index and BAM joints by its own
            # order; the two must agree for a target to reach the right servo.
            if list(self._acts) != list(range(model.nu)):
                raise RuntimeError("the BAM joints are not in actuator order")
            self.layout = _policy_layout(scenario.policy, self.joint_names)
            with contextlib.redirect_stdout(io.StringIO()):  # upstream prints what it loads
                self.policy = upstream.PolicyInference(
                    model, data, bam_ctrl=ctrl, walking_onnx_path=str(scenario.policy),
                    use_projected_gravity=True, new_cmd_obs=self.layout["command_len"] == 13,
                )
                # infer_policy.py's default: the daemon's idle mouth, held by a policy without one
                self.policy.set_mouth(upstream.MOUTH_CLOSED)
                self.policy.set_vel_cmd(*scenario.command)
            self.home = np.asarray(self.policy.full_targets(self.policy.default_pose), dtype=float)
        self.command = tuple(float(v) for v in scenario.command)

        qadr = self._qadr
        mujoco.mj_resetData(model, data)
        data.qpos[qadr:qadr + 3] = (0.0, 0.0, HOME_TRUNK_Z)
        data.qpos[qadr + 3:qadr + 7] = (1.0, 0.0, 0.0, 0.0)
        data.qpos[ctrl.qpos_indexes] = self.home
        mujoco.mj_forward(model, data)
        ctrl.reset(data.qpos)

        self.delay = None
        if scenario.command_delay:
            self.delay = upstream.BamCommandDelay(
                upstream.BAM_DELAY_MIN_LAG, upstream.BAM_DELAY_MAX_LAG, seed=scenario.seed
            )
            self.delay.reset(self.home)
        if self.policy is not None:
            self.policy.bam_delay = self.delay
            self.policy.set_position_targets(self.policy.default_pose)
            observed = self.policy.get_observations().size
            if observed != self.layout["obs_len"]:
                raise RuntimeError(
                    f"the policy reads {self.layout['obs_len']} observations, the model gives {observed}"
                )

        self.kt = np.array(self._bam_params["kt"].value, dtype=float)
        self.resistance = np.array(self._bam_params["R"].value, dtype=float)
        self._friction_dof = mujoco.mjtConstraint.mjCNSTR_FRICTION_DOF.value
        self._foot_column = {model.geom(name).id: i for i, name in enumerate(FOOT_GEOMS)}
        self._contact_force = np.zeros(6)
        self._rotation = np.zeros(9)
        self._coulomb = np.zeros(model.nv)
        self._no_wrench = np.zeros(3)
        self.steps_done = 0

    @property
    def t(self) -> float:
        """Nominal time [s] at the start of the next step."""
        return self.steps_done * self.scenario.timestep

    @property
    def total_mass_kg(self) -> float:
        return float(self.model.body_mass.sum())

    def friction_params(self) -> dict:
        """The BAM friction magnitudes now in force, one value per joint."""
        return {k: np.array(self._bam_params[k].value, dtype=float) for k in self._friction_fit}

    def set_friction_scale(self, joint: str, scale: float) -> None:
        """Set every BAM friction magnitude of ``joint`` to ``scale`` times its fitted value."""
        if joint not in self.joint_names:
            raise ValueError(f"unknown joint {joint!r} in friction_scale")
        index = self.joint_names.index(joint)
        for key, fit in self._friction_fit.items():
            self._bam_params[key].value[index] = fit[index] * scale
        self.friction_scale[joint] = float(scale)

    def set_extra_mass(self, kg: float) -> None:
        """Put a point mass of ``kg`` at the trunk centre of mass, in place of any earlier one."""
        mujoco = self._mujoco
        self.model.body_mass[self.trunk] = self._trunk_mass + kg
        # Constants that depend on mass are computed on a scratch copy of the
        # state, so the running state is left as it is.
        mujoco.mj_setConst(self.model, mujoco.MjData(self.model))
        self.extra_mass_kg = float(kg)

    def set_joint_stop(self, joint: str, centre: float, half_width: float) -> None:
        """Let ``joint`` move only within ``centre +/- half_width`` [rad], against a stiff stop."""
        if joint not in self.joint_names:
            raise ValueError(f"unknown joint {joint!r}")
        if half_width <= 0:
            raise ValueError("a joint stop needs a positive half width")
        index = self.model.joint(joint).id
        self.model.jnt_limited[index] = 1
        self.model.jnt_range[index] = (centre - half_width, centre + half_width)
        self.model.jnt_solref[index] = STOP_SOLREF
        self.model.jnt_solimp[index] = STOP_SOLIMP

    def _backlash_joint(self, joint: str) -> int:
        if joint not in self.joint_names:
            raise ValueError(f"unknown joint {joint!r}")
        return self.model.joint(f"{BACKLASH_PREFIX}{joint}{BACKLASH_SUFFIX}").id

    def backlash_play(self, joint: str) -> float:
        """Total play [rad] of the backlash hinge behind ``joint``."""
        low, high = self.model.jnt_range[self._backlash_joint(joint)]
        return float(high - low)

    def set_backlash(self, joint: str, total_play: float) -> None:
        """Set the total play [rad] of the backlash hinge behind ``joint``, symmetric about zero."""
        if total_play <= 0:
            raise ValueError("backlash play must be positive")
        self.model.jnt_range[self._backlash_joint(joint)] = (-total_play / 2.0, total_play / 2.0)

    def set_command(self, vx: float, vy: float, wz: float) -> None:
        """Velocity command (vx [m/s], vy [m/s], wz [rad/s]) to the policy, trunk frame."""
        if self.policy is None:
            raise ValueError("a command needs a policy; this run is open loop on the gantry")
        with contextlib.redirect_stdout(io.StringIO()):  # upstream prints every command
            self.policy.set_vel_cmd(vx, vy, wz)
        self.command = (float(vx), float(vy), float(wz))

    def step(self) -> dict:
        """Advance one physics step and return what happened in it (see :class:`RunResult`)."""
        mujoco = self._mujoco
        model, data, ctrl, policy, delay = self.model, self.data, self.ctrl, self.policy, self.delay
        qadr, vadr, dofs = self._qadr, self._vadr, self._dofs
        step = self.steps_done
        if policy is not None:
            if step % self.decimation == 0:
                policy.apply_action(policy.infer())  # new target into the delay, or the motors
            target = np.array(delay.command if delay is not None else ctrl.q_target, dtype=float)
        else:
            target = (self.home + squat_offsets(data.time, self.joint_names)
                      if self.scenario.squat else self.home)
            if delay is not None:
                delay.command = np.array(target, dtype=float)
            else:
                ctrl.q_target[:] = target
        if delay is not None:
            delay.apply(ctrl)  # the motors get the target of 3 to 6 steps ago

        mujoco.mju_quat2Mat(self._rotation, data.qpos[qadr + 3:qadr + 7])
        frame = self._rotation.reshape(3, 3)
        if policy is None:
            # A free joint stores its angular velocity in the body frame.
            omega = frame @ data.qvel[vadr + 3:vadr + 6]
            force, moment = gantry_wrench(
                data.qpos[qadr:qadr + 2], data.qvel[vadr:vadr + 2], frame[:, 2], omega
            )
            data.xfrc_applied[self.trunk, :3] = force
            data.xfrc_applied[self.trunk, 3:] = moment
        else:
            force = moment = self._no_wrench  # the policy balances the duck on its own

        ctrl.update()  # BAM: motor torque into data.ctrl, friction budget into the model

        # Nominal time, not data.time: the simulator adds the step up, so its
        # clock is a few 1e-14 s off the multiples that windows are cut at.
        record = {
            "t": step * self.scenario.timestep,
            "q": data.qpos[ctrl.qpos_indexes].copy(),
            "dq": data.qvel[dofs].copy(),
            "q_target": target,
            "torque": data.ctrl[self._acts].copy(),
            "trunk_pos": data.qpos[qadr:qadr + 3].copy(),
            "trunk_quat": data.qpos[qadr + 3:qadr + 7].copy(),
            "trunk_up": frame[:, 2].copy(),
            "gantry_force": np.array(force, dtype=float),
            "gantry_torque": np.array(moment, dtype=float),
        }

        mujoco.mj_step(model, data)

        # Joint friction of the step just taken: the Coulomb part is the
        # friction-loss constraint force, the viscous part is the joint
        # damping. Both act over the displacement dt * v_new of the
        # semi-implicit Euler step, so v_new is the velocity that gives their work.
        coulomb = self._coulomb
        rows = data.efc_type == self._friction_dof
        coulomb[:] = 0.0
        coulomb[data.efc_id[rows]] = data.efc_force[rows]
        velocity = data.qvel[dofs]
        friction_torque = coulomb[dofs] - model.dof_damping[dofs] * velocity
        record["friction_w"] = motor.friction_loss(friction_torque, velocity)
        # Constraint force on the root translation is the sum of all contact
        # forces on the robot: internal constraints cancel there.
        record["ground_force_z"] = float(data.qfrc_constraint[vadr + 2])
        foot_force_z = np.zeros(len(FOOT_GEOMS))
        for index in range(data.ncon):
            contact = data.contact[index]
            on_first = model.geom_bodyid[contact.geom2] == 0  # the other geom is the world
            if not on_first and model.geom_bodyid[contact.geom1] != 0:
                continue  # robot against robot
            column = self._foot_column.get(int(contact.geom1 if on_first else contact.geom2))
            if column is None:
                continue
            mujoco.mj_contactForce(model, data, index, self._contact_force)
            # Rows of contact.frame are the contact axes in world coordinates;
            # the force acts on geom2, and with the opposite sign on geom1.
            f = self._contact_force
            vertical = contact.frame[2] * f[0] + contact.frame[5] * f[1] + contact.frame[8] * f[2]
            foot_force_z[column] += -vertical if on_first else vertical
        record["foot_force_z"] = foot_force_z
        record["copper_w"] = motor.copper_loss(
            motor.phase_current(record["torque"], self.kt), self.resistance
        )
        self.steps_done += 1
        return record

    def motor_params(self) -> dict:
        """Every BAM parameter now in force, as a per-joint array."""
        return {k: np.array(p.value, dtype=float) for k, p in self._bam_params.items()}

    def meta(self) -> dict:
        """Versions, model files and settings of this session, for a run's header."""
        upstream, policy, delay = self._upstream, self.policy, self.delay
        return {
            "mujoco": self._mujoco.__version__,
            "numpy": np.__version__,
            "bam": importlib.metadata.version("better-actuator-models"),
            "microduck_rl_commit": _git_commit(self._root),
            "scene": SCENE,
            "bam_model": upstream.BAM_MODEL,
            "servo_overrides": [[pattern, name] for pattern, name in self.servo_overrides],
            "kp_fw": float(upstream.BAM_KP_FW),
            "vin_min": float(upstream.BAM_VIN_MIN),
            "command_delay": None if delay is None else {
                "min_steps": int(upstream.BAM_DELAY_MIN_LAG),
                "max_steps": int(upstream.BAM_DELAY_MAX_LAG),
                "seed": self.scenario.seed,
            },
            "gantry": None if policy is not None else {
                "kp": GANTRY_KP, "kd": GANTRY_KD,
                "tilt_kp": GANTRY_TILT_KP, "tilt_kd": GANTRY_TILT_KD,
            },
            "policy": None if policy is None else {
                "file": Path(self.scenario.policy).name,
                "sha256": policies.sha256(self.scenario.policy),
                **self.layout,
                "mouth_target_rad": float(policy.mouth_target),
            },
        }


def run(scenario: Scenario) -> RunResult:
    """Simulate ``scenario`` headless and record motor torque, heat and trunk motion."""
    session = Session(scenario)
    steps = int(round(scenario.duration_s / scenario.timestep))
    joints = len(session.joint_names)
    widths = {"t": None, "ground_force_z": None, "trunk_quat": 4, "foot_force_z": len(FOOT_GEOMS),
              "trunk_pos": 3, "trunk_up": 3, "gantry_force": 3, "gantry_torque": 3}
    arrays = {
        key: np.zeros(steps if widths.get(key, joints) is None else (steps, widths.get(key, joints)))
        for key in _STEP_KEYS
    }
    for step in range(steps):
        record = session.step()
        for key in _STEP_KEYS:
            arrays[key][step] = record[key]

    current = motor.phase_current(arrays["torque"], session.kt)
    return RunResult(
        scenario=scenario,
        joint_names=session.joint_names,
        copper_w=motor.copper_loss(current, session.resistance),
        kt=session.kt, resistance=session.resistance,
        total_mass_kg=session.total_mass_kg,
        motor_params=session.motor_params(),
        meta=session.meta(),
        **arrays,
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
