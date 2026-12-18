"""Fault injection (PLAN.md section 5).

=============  ===================================================  ==========================
Fault          Injection at onset                                   Expected sign (PLAN.md)
=============  ===================================================  ==========================
overload       point mass at the trunk centre of mass, 50 to 300 g  heat rises in both legs
friction       the joint's BAM friction magnitudes x1.5 to x5       asymmetry, changed
                                                                    tracking error
jam            the joint held within +/- w of its angle at onset    fast heating, high error,
               by a stiff joint limit, w = 0.25 to 5 deg            no motion
backlash       ``passive_<joint>_backlash`` range widened to        position and velocity
               3 to 12 deg of total play (upstream: 2 deg)          residual
poor cooling   R_th of the servo x1.5 to x2; no physics change      temperature above the
                                                                    model at normal current
=============  ===================================================  ==========================

The friction factor multiplies the unit's own friction, so a run with a unit-to-unit
spread keeps it under the fault. The jam's ``w`` and the backlash's total play are the
design choices of ``docs/m3_design.md``: PLAN.md gives neither a range.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

KINDS = ("overload", "friction", "jam", "backlash", "poor_cooling")

#: closed ranges of the severity of each kind
SEVERITY_RANGE = {
    "overload": (50.0, 300.0),  # g, PLAN.md section 5
    "friction": (1.5, 5.0),  # factor on the BAM friction magnitudes, PLAN.md section 5
    "jam": (0.25, 5.0),  # deg, half width of the travel left (design choice)
    "backlash": (3.0, 12.0),  # deg, total play (design choice; upstream default 2 deg)
    "poor_cooling": (1.5, 2.0),  # factor on R_th, PLAN.md section 5
}
SEVERITY_UNIT = {
    "overload": "g",
    "friction": "x BAM friction",
    "jam": "deg free travel each way",
    "backlash": "deg total play",
    "poor_cooling": "x R_th",
}
EXPECTED_SIGN = {
    "overload": "heat rises in both legs",
    "friction": "asymmetry, changed tracking error",
    "jam": "fast heating, high error, no motion",
    "backlash": "position and velocity residual",
    "poor_cooling": "temperature above the model at normal current",
}

LEG_JOINTS = tuple(
    f"{side}_{part}"
    for side in ("left", "right")
    for part in ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")
)


@dataclass(frozen=True)
class Fault:
    """One fault: what, where, how bad, and from when on [s]."""

    kind: str
    joint: str | None
    severity: float
    onset_s: float

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown fault kind {self.kind!r}; expected one of {KINDS}")
        if self.kind == "overload":
            if self.joint is not None:
                raise ValueError("an overload sits on the trunk: give no joint")
        elif not self.joint:
            raise ValueError(f"a {self.kind} fault needs a joint")
        low, high = SEVERITY_RANGE[self.kind]
        if not low <= self.severity <= high:
            raise ValueError(
                f"{self.kind} severity {self.severity:g} {SEVERITY_UNIT[self.kind]} is outside "
                f"{low:g} to {high:g}"
            )
        if self.onset_s < 0:
            raise ValueError(f"onset must not be negative, got {self.onset_s:g} s")

    @property
    def changes_physics(self) -> bool:
        """Whether the fault acts in the simulator (poor cooling acts on the thermal node only)."""
        return self.kind != "poor_cooling"

    def apply(self, session) -> None:
        """Put the fault into a running :class:`sim_runner.Session`, now."""
        if self.kind == "overload":
            session.set_extra_mass(session.extra_mass_kg + self.severity / 1000.0)
        elif self.kind == "friction":
            session.set_friction_scale(self.joint, session.friction_scale[self.joint] * self.severity)
        elif self.kind == "jam":
            index = session.joint_names.index(self.joint)
            angle = float(session.data.qpos[session.ctrl.qpos_indexes][index])
            session.set_joint_stop(self.joint, angle, math.radians(self.severity))
        elif self.kind == "backlash":
            session.set_backlash(self.joint, math.radians(self.severity))

    def resistance_factor(self, joint_names) -> np.ndarray:
        """Factor on each servo's R_th from onset on (1 everywhere but a poorly cooled servo)."""
        factor = np.ones(len(joint_names))
        if self.kind == "poor_cooling":
            factor[list(joint_names).index(self.joint)] = self.severity
        return factor

    def to_dict(self) -> dict:
        return {"kind": self.kind, "joint": self.joint, "severity": float(self.severity),
                "onset_s": float(self.onset_s)}

    @classmethod
    def from_dict(cls, data: dict) -> "Fault":
        return cls(data["kind"], data["joint"], float(data["severity"]), float(data["onset_s"]))
