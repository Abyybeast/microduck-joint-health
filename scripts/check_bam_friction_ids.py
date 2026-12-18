"""Side check for GATE 0: how BAM's CPU controller finds the joint friction force.

``bam.mujoco.MujocoController.update`` removes the joint friction force from
the external torque before it computes the load-dependent friction budget. It
finds that force by comparing ``efc_id`` of the friction-loss constraints with
the *joint* ids of its actuators. MuJoCo stores the *dof* id there, and BAM's
own training path (``bam/mjlab.py``) matches by dof id.

On a robot with a free joint the two ids differ, so this script:

1. lists both id sets for the Microduck model, and
2. runs the healthy probe squat twice, as shipped and with the comparison done
   by dof id, to show how much the knee heat depends on it.

Nothing is changed on disk: the second run patches the method in memory only.

Usage:  python scripts/check_bam_friction_ids.py
Writes: results/gate0/bam_friction_ids.json
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path

import numpy as np

from joint_health import evaluate
from joint_health import sim_runner as sr

RESULTS = Path(__file__).resolve().parents[1] / "results" / "gate0"
WINDOW = (2.0, 22.0)
KNEES = ("left_knee", "right_knee")


def id_sets() -> dict:
    """Joint ids BAM compares with, and the efc_id values MuJoCo actually reports."""
    import mujoco

    upstream = sr.upstream_module()
    with contextlib.redirect_stdout(io.StringIO()):
        bam_model = upstream.load_bam_model(upstream.BAM_KP_FW, 7.4, upstream.BAM_MAX_CURRENT)
        model, data, ctrl, _ = upstream.load_mujoco_with_bam(
            str(sr.upstream_dir() / sr.SCENE), bam_model, 0.005, 0.1, upstream.BAM_VIN_MIN)
    data.qpos[2] = sr.HOME_TRUNK_Z
    mujoco.mj_forward(model, data)
    ctrl.reset(data.qpos)
    ctrl.update()
    mujoco.mj_step(model, data)
    friction_rows = data.efc_type == mujoco.mjtConstraint.mjCNSTR_FRICTION_DOF.value
    joint_ids = sorted(int(j) for j in ctrl.joint_indexes)
    dof_ids = sorted(int(d) for d in ctrl.dof_indexes)
    efc_ids = sorted(int(i) for i in data.efc_id[friction_rows])
    return {
        "bam_compares_with_joint_ids": joint_ids,
        "actuated_dof_ids": dof_ids,
        "efc_id_of_friction_rows": efc_ids,
        "efc_ids_equal_dof_ids": efc_ids == dof_ids,
        "friction_rows_matched_by_bam": len(set(joint_ids) & set(efc_ids)),
    }


@contextlib.contextmanager
def friction_matched_by_dof_id():
    """Make the controller compare ``efc_id`` with dof ids, in memory only."""
    from bam.mujoco import MujocoController

    shipped = MujocoController.update

    def update(self):
        joint_ids = self.joint_indexes
        self.joint_indexes = list(self.dof_indexes)
        try:
            shipped(self)
        finally:
            self.joint_indexes = joint_ids

    MujocoController.update = update
    try:
        yield
    finally:
        MujocoController.update = shipped


def knee_heat(result: sr.RunResult) -> dict:
    heat = sr.mean_heat(result, *WINDOW)
    return {name: heat[name]["copper_w"] for name in KNEES}


def main() -> int:
    ids = id_sets()
    squat = sr.Scenario(name="squat_healthy", squat=True)
    shipped = knee_heat(sr.run(squat))
    with friction_matched_by_dof_id():
        by_dof = knee_heat(sr.run(squat))
    again = knee_heat(sr.run(squat))
    assert again == shipped, "the in-memory patch leaked into a later run"

    out = {
        "ids": ids,
        "healthy_squat_knee_copper_w": {
            name: {
                "as_shipped": shipped[name],
                "matched_by_dof_id": by_dof[name],
                "difference": evaluate.relative_difference(by_dof[name], shipped[name]),
            }
            for name in KNEES
        },
        "window_s": list(WINDOW),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "bam_friction_ids.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")

    print("joint ids BAM compares with :", ids["bam_compares_with_joint_ids"])
    print("efc_id of the friction rows :", ids["efc_id_of_friction_rows"])
    print("efc_id equals the dof ids   :", ids["efc_ids_equal_dof_ids"])
    print("friction rows BAM matches   :", ids["friction_rows_matched_by_bam"], "of",
          len(ids["efc_id_of_friction_rows"]))
    print(evaluate.markdown_table(
        ["Knee", "As shipped [W]", "Matched by dof id [W]", "diff"],
        [[name, f"{v['as_shipped']:.3f}", f"{v['matched_by_dof_id']:.3f}",
          f"{100 * v['difference']:+.1f}%"]
         for name, v in out["healthy_squat_knee_copper_w"].items()],
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
