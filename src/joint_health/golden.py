"""Golden runs: three short runs whose recorded arrays must stay bit for bit the same.

The digests were recorded from ``sim_runner.run`` at commit 58f4b0e (``sim_runner.py``
unchanged since 3b296e4), before the loop moved into :class:`sim_runner.Session`.
``tests/test_session.py`` checks them; the web page's Report tab lists them.
"""

from __future__ import annotations

import hashlib

import numpy as np

from . import policies
from . import sim_runner as sr

#: platform and MuJoCo build the digests were recorded on; elsewhere the last bits may differ
RECORDED_ON = ("win32", "4.2.0")
RECORDED_AT = "58f4b0e"


def digest(result: sr.RunResult) -> str:
    """sha256 over every recorded array, in the order the runner stores them."""
    hasher = hashlib.sha256()
    for name in sr._ARRAYS:
        hasher.update(np.ascontiguousarray(getattr(result, name), dtype=np.float64).tobytes())
    return hasher.hexdigest()


def cases() -> dict:
    """name -> (scenario, description, digest)."""
    policy = str(policies.policy_path("velstand.onnx"))
    return {
        "walk_turn_delay_seed3": (
            sr.Scenario(name="walk", duration_s=3.0, policy=policy, command=(0.3, 0.0, 0.5),
                        command_delay=True, seed=3),
            "policy, vx 0.3 m/s and wz 0.5 rad/s, command delay seed 3, 3 s",
            "a20bd587599fdf066178e0319fce856aa29bacae9b128abe1eb5031ad8a74b71",
        ),
        "squat_worn_knee_mass": (
            sr.Scenario(name="worn", duration_s=3.0, squat=True,
                        friction_scale={"left_knee": 5.0}, trunk_extra_mass_kg=0.2),
            "gantry squat, left knee friction x5, +0.2 kg on the trunk, 3 s",
            "700066fbf7ea98798a186762ba4c81b2d1ec731a05e2ac1afa81c81a62414466",
        ),
        "squat_delay_seed1": (
            sr.Scenario(name="squat", duration_s=3.0, squat=True, command_delay=True, seed=1),
            "gantry squat, command delay seed 1, 3 s",
            "ce5fd3c20a671af13064fa26c3ed0b580f6b2bb7fde72de03c9ee43b09862688",
        ),
    }
