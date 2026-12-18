"""Gait measures from the recorded trunk motion: travel, turning, tilt.

Quaternions are MuJoCo's ``(w, x, y, z)`` of the trunk in the world frame.
Every windowed measure uses the samples with ``t_start <= t < t_end``.
"""

from __future__ import annotations

import numpy as np

#: tilt from vertical beyond which a duck counts as fallen, as upstream's velstand bench counts it
FALL_TILT_DEG = 60.0


def _inside(t, t_start, t_end) -> np.ndarray:
    inside = np.flatnonzero((np.asarray(t) >= t_start) & (np.asarray(t) < t_end))
    if inside.size < 2:
        raise ValueError(f"no samples between {t_start} s and {t_end} s")
    return inside


def yaw(quat) -> np.ndarray:
    """Heading angle [rad] of the trunk x axis about the vertical, unwrapped over time."""
    w, x, y, z = np.moveaxis(np.asarray(quat, dtype=float), -1, 0)
    return np.unwrap(np.arctan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def yaw_rate(t, quat, t_start, t_end) -> float:
    """Mean turning rate [rad/s] over the window."""
    inside = _inside(t, t_start, t_end)
    heading = yaw(quat)
    first, last = inside[0], inside[-1]
    return float((heading[last] - heading[first]) / (t[last] - t[first]))


def forward_speed(t, pos, quat, t_start, t_end) -> float:
    """Mean speed [m/s] along the trunk heading: path speed, positive forward.

    Each displacement between two samples is projected on the heading at its
    middle, so walking a curve counts its whole length and side-stepping counts
    nothing.
    """
    inside = _inside(t, t_start, t_end)
    heading = yaw(quat)[inside]
    middle = 0.5 * (heading[1:] + heading[:-1])
    step = np.diff(np.asarray(pos)[inside, :2], axis=0)
    along = step[:, 0] * np.cos(middle) + step[:, 1] * np.sin(middle)
    return float(along.sum() / (t[inside[-1]] - t[inside[0]]))


def net_travel(t, pos, t_start, t_end) -> float:
    """Straight-line horizontal distance [m] from the first to the last sample of the window."""
    inside = _inside(t, t_start, t_end)
    pos = np.asarray(pos)
    return float(np.linalg.norm(pos[inside[-1], :2] - pos[inside[0], :2]))


def tilt_deg(trunk_up) -> np.ndarray:
    """Angle [deg] between the trunk z axis and the world vertical."""
    return np.degrees(np.arccos(np.clip(np.asarray(trunk_up)[..., 2], -1.0, 1.0)))


def fell(trunk_up, limit_deg: float = FALL_TILT_DEG) -> bool:
    """True once the trunk has tilted past ``limit_deg`` at any sample."""
    return bool(np.any(tilt_deg(trunk_up) > limit_deg))


def leg_joints(joint_names) -> list:
    """Indices of the ten leg joints (named ``left_*`` and ``right_*``)."""
    return [i for i, name in enumerate(joint_names) if name.startswith(("left_", "right_"))]
