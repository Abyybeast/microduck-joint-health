"""What the console knows about the live run, built from the server's messages.

No Qt in here, so the numbers the console shows (KPIs, callouts, the joints table, events, the run
state) are tested on their own. A value that is not known yet is ``None``; the window shows "–".
"""

from __future__ import annotations

from collections import deque

from ..live import params as P

#: joints with a callout card on the 3D view: the leg joints that carry the robot's weight
CALLOUT_JOINTS = ("left_hip_pitch", "left_knee", "left_ankle", "right_hip_pitch", "right_knee", "right_ankle")
HISTORY_S = 60.0


class Feed:
    def __init__(self, history_s: float = HISTORY_S):
        self.history_s = history_s
        self.init: dict | None = None
        self.status: dict | None = None
        self.stats: dict | None = None
        self.pose: dict | None = None
        self.last_row: dict | None = None
        self.history: deque = deque()
        self.events: deque = deque(maxlen=1000)
        self.paused, self.speed, self.rt = False, 1.0, 0.0
        self.link, self.link_text = "connecting", ""
        self.acks: dict[int, dict] = {}
        self.last_ack: dict | None = None
        self.faults: list[dict] = []
        self.joints: list[str] = []
        self.servo: dict[str, str] = {}
        self.bodies: list[str] = []

    # ---- messages --------------------------------------------------------------------------
    def apply(self, msg: dict) -> set[str]:
        """Take one message; returns the names of what changed."""
        kind = msg.get("type")
        if kind == "init":
            self.init = msg
            self.joints = list(msg["joints"])
            overrides = msg["meta"].get("servo_overrides") or []
            self.servo = {j: P.servo_of(j, overrides) for j in self.joints}
            self.bodies = [b["name"] for b in msg["bodies"]]
            self.status, self.pose = msg["status"], msg["pose"]
            self.paused, self.speed = bool(msg.get("paused")), float(msg.get("speed", 1.0))
            self.faults = [dict(f) for f in msg.get("faults", [])]
            self.stats, self.last_row = None, None
            self.history.clear()
            self.events.clear()
            self.events.extend(msg.get("events", []))
            return {"init", "status", "pose", "stats", "rows", "events"}
        if kind == "rows":
            changed = {"status", "pose"}
            for row in msg["rows"]:
                self.history.append(row)
                self.last_row = row
            if msg["rows"]:
                changed.add("rows")
                newest = self.last_row["t"]
                while self.history and self.history[0]["t"] < newest - self.history_s - 1e-9:
                    self.history.popleft()
            if msg["events"]:
                self.events.extend(msg["events"])
                changed.add("events")
            self.status, self.pose = msg["status"], msg["pose"]
            self.rt, self.paused, self.speed = float(msg["rt"]), bool(msg["paused"]), float(msg["speed"])
            if "stats" in msg:
                self.stats = msg["stats"]
                changed.add("stats")
            return changed
        if kind == "msg":
            t = self.status["t"] if self.status else 0.0
            self.events.append({"t": t, "level": "warn", "text": msg["text"]})
            return {"events"}
        if kind == "ack":
            self.acks[msg["id"]] = msg
            self.last_ack = msg
            return {"ack"}
        if kind == "link":
            self.link, self.link_text = msg["state"], msg.get("text", "")
            return {"link"}
        return set()

    # ---- what the window shows ---------------------------------------------------------------
    def ready(self) -> bool:
        return bool(self.stats and self.stats.get("ready"))

    def kpis(self) -> dict:
        """5 s means once the window is full, else None."""
        s = self.stats if self.ready() else {}
        return {key: s.get(key) for key in
                ("leg_copper_w", "leg_friction_w", "speed", "yaw_rate", "max_tilt_deg", "knee_ratio")}

    def callouts(self) -> list[dict]:
        """One card per leg joint that carries the weight: 1 s copper heat, torque, and where it points."""
        out = []
        for joint in CALLOUT_JOINTS:
            if joint not in self.joints:
                continue
            row = self.last_row or {}
            index = self.joints.index(joint)
            anchor = self.pose["joint_pos"][index] if self.pose else (0.0, 0.0, 0.0)
            s = self.stats if self.ready() else {}
            out.append({"joint": joint, "servo": self.servo.get(joint, ""),
                        "copper_w": row.get("cu1_" + joint), "torque_nm": row.get("tau_" + joint),
                        "temp_c": row.get("T_" + joint),
                        "steady_5s_c": (s.get("steady_c") or {}).get(joint),
                        "anchor": tuple(anchor)})
        return out

    def limit_c(self) -> float | None:
        """The servo firmware's Temperature Limit of this run, from the run settings."""
        return (self.init or {}).get("settings", {}).get("limit_c")

    def hottest(self) -> tuple[str | None, float | None]:
        """The servo with the highest model temperature in the last row, and that temperature."""
        row = self.last_row or {}
        temps = [(row["T_" + j], j) for j in self.joints if row.get("T_" + j) is not None]
        if not temps:
            return None, None
        temp, joint = max(temps)
        return joint, temp

    def joint_table(self) -> list[dict]:
        row = self.last_row or {}
        s = self.stats if self.ready() else {}
        scale = (self.status or {}).get("friction_scale", {})
        table = []
        for joint in self.joints:
            table.append({
                "joint": joint, "servo": self.servo.get(joint, ""),
                "angle_rad": row.get("q_" + joint), "target_rad": row.get("qt_" + joint),
                "torque_nm": row.get("tau_" + joint), "copper_1s_w": row.get("cu1_" + joint),
                "copper_5s_w": (s.get("copper_w") or {}).get(joint),
                "friction_5s_w": (s.get("friction_w") or {}).get(joint),
                "torque_rms_5s_nm": (s.get("torque_rms") or {}).get(joint),
                "temp_c": row.get("T_" + joint),
                "steady_5s_c": (s.get("steady_c") or {}).get(joint),
                "time_to_limit_s": (s.get("time_to_limit_s") or {}).get(joint),
                "friction_scale": scale.get(joint, 1.0),
            })
        return table

    def series(self, key: str) -> list[tuple[float, float]]:
        """(t, value) of one row column over the kept history, skipping values not known yet."""
        return [(row["t"], row[key]) for row in self.history if row.get(key) is not None]

    def run_state(self) -> tuple[str, str]:
        """(label, tone) for the state pill: tone is ok, warn or bad."""
        st = self.status or {}
        if st.get("fallen"):
            return "Fell", "bad"
        if st.get("down"):
            return "Off its feet", "bad"
        if self.paused:
            return "Paused", "warn"
        return "Running", "ok"
