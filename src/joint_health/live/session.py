"""One live run: a :class:`sim_runner.Session` with operator commands, timed faults,
test sequences, and the rows, events and statistics the two UIs show.

Rows come every 20 ms of simulated time (4 physics steps, the policy period).
Heat and torque in a row are means over its 4 steps; ``cu1_*`` is the copper heat
over the last 1 s. :meth:`LiveSession.stats` gives means over the last 5 s, and
only once 5 s have run since the last reset.

``T_*`` is the model temperature of each servo at the end of the row: one thermal
node per servo (:mod:`joint_health.thermal`), stepped exactly at every physics step
with that step's copper and friction heat, from the ambient temperature at the reset.
"""

from __future__ import annotations

import math
import time
from collections import deque
from pathlib import Path

import numpy as np

from .. import gait, policies, thermal
from .. import sim_runner as sr
from . import params as P

#: what the servo firmware does past its limit (ROBOTIS XL330-M288-T e-Manual, Temperature Limit(31) and
#: Shutdown(63)); the simulation keeps the torque on, so the text says what the real servo would do
LIMIT_NOTE = ("the real servo sets its Overheating Error and, with the default Shutdown(63) = 53 (overheating "
              "bit set), turns its torque off; this simulation keeps the torque on")

LOG_STEPS = 4  # physics steps per row: 20 ms
WINDOW_S = 5.0  # statistics window
SHORT_S = 1.0  # window of the 1 s means in each row
SETTING_IDS = set(P.DEFAULT_SETTINGS)
COLLISION_GROUP = 3  # geom group of the collision shapes in the upstream MJCF
#: joints the schematic joins with sticks, base to tip
CHAINS = (
    ("left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle"),
    ("right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle"),
    ("neck_pitch", "head_pitch", "head_yaw", "head_roll"),
)


#: GATE 1's limit on the share of the floor force that goes through parts other than the feet
OFF_FEET_LIMIT = 0.05


class OffFeetWatch:
    """GATE 1's on-feet check over a sliding window of rows: 1 - feet / floor force.

    ``update`` returns "down" when the share goes above the limit, and "up" once it has
    stayed at or under the limit for a whole window, so a single good row does not flap it.
    """

    def __init__(self, rows: int, limit: float = OFF_FEET_LIMIT):
        self.feet: deque = deque(maxlen=rows)
        self.ground: deque = deque(maxlen=rows)
        self.limit, self.down, self.share, self._good = limit, False, None, 0

    def update(self, feet: float, ground: float) -> str | None:
        self.feet.append(feet)
        self.ground.append(ground)
        if len(self.ground) < self.ground.maxlen:
            return None
        total = sum(self.ground)
        self.share = 1.0 - sum(self.feet) / total if total > 0 else 1.0
        over = self.share > self.limit + 1e-12
        self._good = 0 if over else self._good + 1
        if not self.down and over:
            self.down = True
            return "down"
        if self.down and self._good >= self.ground.maxlen:
            self.down = False
            return "up"
        return None


def _r(value: float, digits: int = 5) -> float:
    """Round to ``digits`` significant digits: rows travel as JSON 50 times a second."""
    value = float(value)
    return float(f"{value:.{digits}g}") if math.isfinite(value) else None


class LiveSession:
    """A simulation the operator drives while it runs."""

    def __init__(self, settings: dict | None = None):
        self.settings = dict(P.DEFAULT_SETTINGS)
        self._apply_settings(settings)
        self.faults: list[dict] = []
        self.sequence: dict | None = None
        self.command_source = "start"
        self._events: list[dict] = []
        self._build()

    # ---- settings and reset ------------------------------------------------------
    def _apply_settings(self, settings: dict | None) -> None:
        for key, value in (settings or {}).items():
            if key not in SETTING_IDS:
                raise ValueError(f"unknown setting {key!r}")
            if key == "mode":
                if value not in [m for m, _ in P.MODES]:
                    raise ValueError(f"unknown mode {value!r}")
            elif key == "command_delay":
                value = bool(value)
            elif key == "seed":
                value = int(value)
                if value < 0:
                    raise ValueError("the seed cannot be negative")
            elif key == "vin":
                value = float(value)
                if value < 6.0:
                    raise ValueError("the battery voltage cannot be below the 6.0 V floor of BAM")
            elif key == "vin_drop_gain":
                value = float(value)
                if value < 0:
                    raise ValueError("the voltage sag gain cannot be negative")
            elif key in ("capacity_j_per_k", "resistance_k_per_w"):
                value = float(value)
                if not value > 0:
                    raise ValueError("a heat capacity and a thermal resistance must be positive")
            elif key == "ambient_c":
                value = float(value)
                if value < -273.15:
                    raise ValueError("the air cannot be below absolute zero")
            elif key == "limit_c":
                value = float(value)
                if not 0.0 <= value <= 100.0:
                    raise ValueError("the firmware Temperature Limit takes 0 to 100 °C")
            self.settings[key] = value

    def scenario(self) -> sr.Scenario:
        mode = self.settings["mode"]
        policy = None
        if mode == "policy":
            path = policies.policy_path("velstand.onnx")
            if not Path(path).is_file():
                raise FileNotFoundError("velstand.onnx is not in the cache: run `joint-health fetch-policy`")
            policy = str(path)
        return sr.Scenario(
            name=f"live-{mode}", duration_s=0.0, squat=mode == "gantry_squat",
            vin=float(self.settings["vin"]), vin_drop_gain=float(self.settings["vin_drop_gain"]),
            policy=policy, command_delay=bool(self.settings["command_delay"]),
            seed=int(self.settings["seed"]),
        )

    def _build(self) -> None:
        self.session = sr.Session(self.scenario())
        self.joint_names = self.session.joint_names
        self._legs = gait.leg_joints(self.joint_names)
        self._block: list[dict] = []
        self._rows: list[dict] = []
        self._hist: deque = deque(maxlen=int(round(WINDOW_S / (LOG_STEPS * self.session.scenario.timestep))) + 1)
        self._rest = 0.0
        self.fallen = False
        self._applied_mass = 0.0
        self._meta = None
        self._row_dt = LOG_STEPS * self.session.scenario.timestep
        self._short_rows = int(round(SHORT_S / self._row_dt))
        self._feet = OffFeetWatch(self._short_rows)
        self.thermal = thermal.ThermalParams(**{k: float(self.settings[k]) for k in P.THERMAL_IDS})
        self.temp = np.full(len(self.joint_names), self.thermal.ambient_c)
        self._over_limit = np.zeros(len(self.joint_names), dtype=bool)  # a servo that starts past it alarms too
        self.started_wall = time.time()

    def reset(self, settings: dict | None = None) -> None:
        """Start the run again from the home pose; faults stay and count from t = 0."""
        self._apply_settings(settings)
        if self.sequence is not None:
            self._event("info", f"sequence {self.sequence['name']} stopped by the reset")
        self.sequence = None
        self.command_source = "start"
        self._build()
        self._event("info", f"reset: {dict(P.MODES)[self.settings['mode']]}")

    # ---- operator inputs ---------------------------------------------------------
    def set_command(self, vx: float, vy: float, wz: float, source: str = "operator") -> None:
        if self.session.policy is None:
            raise ValueError("a velocity command needs the policy mode; this run is on the gantry")
        wanted = {"vx": float(vx), "vy": float(vy), "wz": float(wz)}
        got = {k: min(max(v, P.COMMAND_LIMITS[k][0]), P.COMMAND_LIMITS[k][1]) for k, v in wanted.items()}
        if got != wanted:
            self._event("warn", "command limited to the trained range: "
                        + ", ".join(f"{k} {wanted[k]:g} -> {got[k]:g}" for k in got if got[k] != wanted[k]))
        if source != "sequence" and self.sequence is not None:
            self._event("info", f"sequence {self.sequence['name']} stopped: the operator took over")
            self.sequence = None
        self.session.set_command(got["vx"], got["vy"], got["wz"])
        self.command_source = source
        self._event("info", f"command vx {got['vx']:+.2f} m/s, vy {got['vy']:+.2f} m/s, "
                            f"wz {got['wz']:+.2f} rad/s ({source})")

    def set_faults(self, rows: list[dict]) -> None:
        """Replace the scenario rows. Each: kind, joint, value, start [s], duration [s] (0 = to the end)."""
        clean = []
        for row in rows:
            kind = row.get("kind")
            if kind not in P.FAULT_KINDS:
                raise ValueError(f"unknown fault kind {kind!r}")
            joint = row.get("joint") if kind == "friction" else None
            if kind == "friction" and joint not in self.joint_names:
                raise ValueError(f"unknown joint {joint!r}")
            value, start = float(row.get("value", 0.0)), float(row.get("start", 0.0))
            duration = float(row.get("duration") or 0.0)
            if value < P.FAULT_KINDS[kind]["min"]:
                raise ValueError(f"{P.FAULT_KINDS[kind]['label']} cannot be negative")
            if start < 0 or duration < 0:
                raise ValueError("a fault cannot start or last a negative time")
            clean.append({"kind": kind, "joint": joint, "value": value, "start": start, "duration": duration})
        self.faults = clean
        self._event("info", f"scenario: {len(clean)} fault row(s)")
        self._apply_faults(self.session.t)

    def run_sequence(self, name: str) -> None:
        if name not in P.SEQUENCES:
            raise ValueError(f"unknown sequence {name!r}")
        if self.settings["mode"] != "policy":
            raise ValueError("test sequences drive the policy; switch Driven by to the policy and reset")
        self.reset()
        spec = P.SEQUENCES[name]
        self.sequence = {"name": name, "label": spec["label"], "steps": spec["steps"], "next": 0,
                         "length_s": spec["length_s"]}
        self._event("info", f"sequence started: {spec['label']}")
        self._sequence_tick(0.0)

    # ---- stepping ----------------------------------------------------------------
    def _sequence_tick(self, t: float) -> None:
        seq = self.sequence
        if seq is None:
            return
        while seq["next"] < len(seq["steps"]) and seq["steps"][seq["next"]][0] <= t + 1e-9:
            self.set_command(*seq["steps"][seq["next"]][1], source="sequence")
            seq["next"] += 1
        if t >= seq["length_s"] - 1e-9:
            self.set_command(0.0, 0.0, 0.0, source="sequence")
            self._event("info", f"sequence done: {seq['label']}")
            self.sequence = None

    def _apply_faults(self, t: float) -> None:
        scales = {name: 1.0 for name in self.joint_names}
        mass = 0.0
        for f in self.faults:
            if f["start"] - 1e-9 <= t and (f["duration"] <= 0 or t < f["start"] + f["duration"] - 1e-9):
                if f["kind"] == "friction":
                    scales[f["joint"]] *= f["value"]
                else:
                    mass += f["value"]
        for name, scale in scales.items():
            if scale != self.session.friction_scale[name]:
                self.session.set_friction_scale(name, scale)
                if scale == 1.0:
                    self._event("info", f"t = {t:.2f} s: {name} friction back to the fit (fault off)")
                else:
                    self._event("warn", f"t = {t:.2f} s: {name} friction x{scale:g} on")
        if mass != self._applied_mass:
            self.session.set_extra_mass(mass)
            self._applied_mass = mass
            self._event("warn" if mass else "info",
                        f"t = {t:.2f} s: mass on the trunk {mass:g} kg" + (" on" if mass else " (fault off)"))

    def advance_steps(self, count: int) -> int:
        """Run up to ``count`` physics steps; a fallen duck runs none. Returns the steps run."""
        for done in range(count):
            if self.fallen:
                return done
            t = self.session.t
            self._sequence_tick(t)
            if self.faults or self._applied_mass or any(s != 1.0 for s in self.session.friction_scale.values()):
                self._apply_faults(t)
            out = self.session.step()
            self.temp = thermal.step_c(self.temp, out["copper_w"] + out["friction_w"],
                                       self.session.scenario.timestep, self.thermal)
            self._block.append(out)
            if len(self._block) == LOG_STEPS:
                self._emit_row()
        return count

    def advance(self, dt_sim: float, budget_s: float = math.inf) -> float:
        """Advance ``dt_sim`` seconds of simulated time within ``budget_s`` of wall time.

        Steps that do not fit the budget are dropped, so a slow machine slows the
        simulation down instead of skipping physics. Returns the simulated seconds run.
        """
        h = self.session.scenario.timestep
        self._rest += dt_sim
        wanted = int(self._rest / h + 1e-9)
        start, done = time.perf_counter(), 0
        while done < wanted and not self.fallen:
            if done and done % 8 == 0 and time.perf_counter() - start > budget_s:
                break
            done += self.advance_steps(1)
        self._rest = 0.0 if done < wanted else self._rest - wanted * h
        return done * h

    def _emit_row(self) -> None:
        block, self._block = self._block, []
        last = block[-1]
        t = self.session.t
        tau = np.mean([b["torque"] for b in block], axis=0)
        cu = np.mean([b["copper_w"] for b in block], axis=0)
        fr = np.mean([b["friction_w"] for b in block], axis=0)
        foot = np.mean([b["foot_force_z"] for b in block], axis=0)
        ground = float(np.mean([b["ground_force_z"] for b in block]))
        change = self._feet.update(float(foot.sum()), ground)
        tilt = float(gait.tilt_deg(last["trunk_up"]))
        self._hist.append({"t": t, "pos": last["trunk_pos"], "quat": last["trunk_quat"],
                           "cu": cu, "fr": fr, "tau": tau, "tilt": tilt})
        recent = list(self._hist)[-self._short_rows:]
        full = len(recent) >= self._short_rows  # a 1 s mean only once 1 s has run since the reset
        cu1 = np.mean([h["cu"] for h in recent], axis=0) if full else np.full(len(self.joint_names), np.nan)
        v_fwd = yaw_rate = None
        if full:
            ts = np.array([h["t"] for h in recent])
            pos = np.array([h["pos"] for h in recent])
            quat = np.array([h["quat"] for h in recent])
            v_fwd = gait.forward_speed(ts, pos, quat, ts[0], ts[-1] + 1e-9)
            yaw_rate = gait.yaw_rate(ts, quat, ts[0], ts[-1] + 1e-9)
        cmd = self.session.command
        row = {
            "t": round(t, 6), "cmd_vx": cmd[0], "cmd_vy": cmd[1], "cmd_wz": cmd[2],
            "v_fwd": None if v_fwd is None else _r(v_fwd), "yaw_rate": None if yaw_rate is None else _r(yaw_rate),
            "tilt": _r(tilt, 4), "z": _r(last["trunk_pos"][2], 4),
            "foot_l": _r(foot[0], 4), "foot_r": _r(foot[1], 4), "ground": _r(ground, 4),
            "off_feet": None if self._feet.share is None else _r(self._feet.share, 4),
            "leg_cu1": _r(cu1[self._legs].sum()),
        }
        for i, name in enumerate(self.joint_names):
            row["q_" + name] = _r(last["q"][i])
            row["qt_" + name] = _r(last["q_target"][i])
            row["tau_" + name] = _r(tau[i])
            row["cu_" + name] = _r(cu[i])
            row["fr_" + name] = _r(fr[i])
            row["cu1_" + name] = _r(cu1[i])
            row["T_" + name] = _r(self.temp[i])
        self._rows.append(row)
        over = self.temp > self.thermal.limit_c
        for i in np.flatnonzero(over & ~self._over_limit):
            self._event("alarm", f"{self.joint_names[i]} passed its {self.thermal.limit_c:g} °C Temperature Limit "
                                 f"at t = {t:.2f} s (model {self.temp[i]:.1f} °C): {LIMIT_NOTE}")
        self._over_limit = over
        if change == "down":
            self._event("alarm", f"off its feet: {100 * self._feet.share:.1f} % of the floor force goes through "
                                 f"other parts over the last {SHORT_S:g} s (GATE 1 limit "
                                 f"{100 * OFF_FEET_LIMIT:.0f} %)")
        elif change == "up":
            self._event("info", f"back on its feet: at most {100 * OFF_FEET_LIMIT:.0f} % off the feet "
                                f"for {SHORT_S:g} s")
        if tilt > gait.FALL_TILT_DEG and not self.fallen:
            self.fallen = True
            self._event("alarm", f"fell: trunk tilt {tilt:.0f} deg at t = {t:.2f} s; reset to go on")

    # ---- what the UIs read -------------------------------------------------------
    def _event(self, level: str, text: str) -> None:
        self._events.append({"t": round(self.session.t, 3) if hasattr(self, "session") else 0.0,
                             "wall": time.time(), "level": level, "text": text})

    def take_rows(self) -> list[dict]:
        rows, self._rows = self._rows, []
        return rows

    def take_events(self) -> list[dict]:
        events, self._events = self._events, []
        return events

    def stats(self) -> dict:
        """Means over the last 5 s; ``ready`` is False until 5 s have run since the reset."""
        t = self.session.t
        out = {"window_s": WINDOW_S, "t": t, "ready": False}
        hist = [h for h in self._hist if h["t"] > t - WINDOW_S - 1e-9]
        if t < WINDOW_S - 1e-9 or len(hist) < 2:
            return out
        names = self.joint_names
        cu = np.mean([h["cu"] for h in hist], axis=0)
        fr = np.mean([h["fr"] for h in hist], axis=0)
        tau = np.sqrt(np.mean([h["tau"] ** 2 for h in hist], axis=0))
        ts = np.array([h["t"] for h in hist])
        pos = np.array([h["pos"] for h in hist])
        quat = np.array([h["quat"] for h in hist])
        left, right = names.index("left_knee"), names.index("right_knee")
        heat = cu + fr
        steady = thermal.steady_state_c(heat, self.thermal)
        to_limit = thermal.time_to_limit_s(self.temp, heat, self.thermal)
        out.update({
            "temp_c": {n: float(self.temp[i]) for i, n in enumerate(names)},
            "steady_c": {n: float(steady[i]) for i, n in enumerate(names)},
            "time_to_limit_s": {n: None if math.isinf(to_limit[i]) else float(to_limit[i])
                                for i, n in enumerate(names)},
            "limit_c": self.thermal.limit_c,
            "ready": True,
            "copper_w": {n: float(cu[i]) for i, n in enumerate(names)},
            "friction_w": {n: float(fr[i]) for i, n in enumerate(names)},
            "torque_rms": {n: float(tau[i]) for i, n in enumerate(names)},
            "leg_copper_w": float(cu[self._legs].sum()),
            "leg_friction_w": float(fr[self._legs].sum()),
            "speed": gait.forward_speed(ts, pos, quat, ts[0], ts[-1] + 1e-9),
            "yaw_rate": gait.yaw_rate(ts, quat, ts[0], ts[-1] + 1e-9),
            "max_tilt_deg": float(max(h["tilt"] for h in hist)),
            "knee_ratio": float(cu[left] / cu[right]) if cu[right] > 0 else None,
        })
        return out

    def pose(self) -> dict:
        model, data, ctrl = self.session.model, self.session.data, self.session.ctrl
        joints = [int(j) for j in ctrl.joint_indexes]
        feet = [model.geom(name).id for name in sr.FOOT_GEOMS]
        return {
            "body_pos": np.round(data.xpos, 5).tolist(),
            "body_quat": np.round(data.xquat, 5).tolist(),
            "joint_pos": np.round(data.xanchor[joints], 5).tolist(),
            "foot_pos": np.round(data.geom_xpos[feet], 5).tolist(),
        }

    def status(self) -> dict:
        seq = self.sequence
        return {
            "t": round(self.session.t, 3), "mode": self.settings["mode"], "fallen": self.fallen,
            "down": self._feet.down,
            "command": list(self.session.command), "command_source": self.command_source,
            "sequence": None if seq is None else {"name": seq["name"], "label": seq["label"],
                                                  "left_s": round(max(0.0, seq["length_s"] - self.session.t), 2)},
            "friction_scale": {n: s for n, s in self.session.friction_scale.items() if s != 1.0},
            "extra_mass_kg": self.session.extra_mass_kg, "total_mass_kg": self.session.total_mass_kg,
        }

    def meta(self) -> dict:
        if self._meta is None:
            self._meta = self.session.meta()
        return self._meta

    def param_rows(self) -> list[dict]:
        rows = []
        for p in P.PARAMS:
            row = dict(p)
            if p["id"] in self.settings:
                row["value"] = self.settings[p["id"]]
            elif p["id"] == "time_constant_s":
                row["value"] = self.thermal.time_constant_s
            rows.append(row)
        return rows + P.servo_rows(self.joint_names, self.session.motor_params(), self.session.servo_overrides)

    def schematic(self) -> dict:
        """Boxes for the web page's duck: the bounding box of each collision shape, in its body's frame.

        Boxes only, never the meshes: the upstream meshes are CC BY-NC-SA (PLAN.md section 10).
        """
        import mujoco

        model = self.session.model
        boxes = []
        for g in range(model.ngeom):
            body = int(model.geom_bodyid[g])
            if body == 0 or model.geom_group[g] != COLLISION_GROUP:
                continue
            rot = np.zeros(9)
            mujoco.mju_quat2Mat(rot, model.geom_quat[g])
            frame = rot.reshape(3, 3)
            centre, half = model.geom_aabb[g][:3], model.geom_aabb[g][3:]
            boxes.append({
                "name": model.geom(g).name or f"{model.body(body).name}_{g}", "body": body,
                "pos": np.round(model.geom_pos[g] + frame @ centre, 5).tolist(),
                "rot": np.round(rot, 6).tolist(), "half": np.round(half, 5).tolist(),
            })
        return {"boxes": boxes, "chains": [list(c) for c in CHAINS], "feet": list(sr.FOOT_GEOMS)}

    def init_message(self) -> dict:
        model = self.session.model
        params = self.param_rows()
        commands = [dict(c, value=self.session.command[k]) for k, c in enumerate(P.COMMANDS)]
        return {
            "type": "init",
            "joints": list(self.joint_names),
            "legs": [self.joint_names[i] for i in self._legs],
            "bodies": [{"name": model.body(b).name, "parent": int(model.body_parentid[b])}
                       for b in range(model.nbody)],
            "params": params, "commands": commands,
            "faults": self.faults, "fault_kinds": P.FAULT_KINDS,
            "sequences": [{"id": k, "label": v["label"], "length_s": v["length_s"]} for k, v in P.SEQUENCES.items()],
            "settings": self.settings, "defaults": dict(P.DEFAULT_SETTINGS), "meta": self.meta(),
            "provenance": P.provenance(params + P.COMMANDS),
            "window_s": WINDOW_S, "log_dt": self._row_dt, "short_s": SHORT_S,
            "status": self.status(), "pose": self.pose(), "schematic": self.schematic(),
        }
