# microduck-joint-health

Condition monitoring for the 15 servos of the [Microduck](https://github.com/pollen-robotics/microduck)
robot: find the joint that is in trouble, say why, and estimate the time left before it overheats.

**Status: milestone M0 of [PLAN.md](PLAN.md). Simulation only.** No detector exists yet, the thermal
model is not written, and nothing here has been compared with a real robot.

## What exists

- `src/joint_health/motor.py`: phase current, supply current and winding heat of the servo motor.
- `src/joint_health/sim_runner.py`: a headless run of the upstream robot model with the BAM servo
  models, a virtual gantry that keeps the trunk upright without carrying weight, and an open-loop squat.
- `joint-health run`: one run from the command line.
- `scripts/gate0_reproduce.py`: reproduces the standing and squat probe of PLAN.md section 3.

## GATE 0 result

`scripts/gate0_reproduce.py` writes [results/gate0/comparison.md](results/gate0/comparison.md).
All six probe cases come out within 4% of the plan (the criterion is 15% for the healthy squat).
Heat in that table is copper loss only, `(motor torque / kt)^2 * R`.

Two things in that report limit what the numbers mean:

- The probe squat is not a steady exercise. With the open-loop command the duck sinks, and after
  about 25 s the knees stop moving and hold a deep crouch. The mean from 2 s to 22 s is the mean of
  that transient.
- The gantry carries no weight, but in the crouch it holds the trunk with about 0.6 N m at a tilt of
  up to 18 degrees.

`scripts/check_bam_friction_ids.py` records a side finding about the upstream BAM controller
([results/gate0/bam_friction_ids.json](results/gate0/bam_friction_ids.json)).

## Setup

The upstream sources stay outside this repository, pinned to fixed commits. Python 3.12 and
[uv](https://docs.astral.sh/uv/) are assumed; no GPU, PyTorch or Warp is needed.

```sh
# 1. this repository, with the pinned upstream clone next to it
git clone https://github.com/pollen-robotics/microduck_rl.git ../upstream/microduck_rl
git -C ../upstream/microduck_rl checkout 5cb94acc14fdaeca0e0e2b20e076b18761db0aaf

# 2. the light environment
uv venv --python 3.12
uv pip install -e ".[sim,dev]"
uv pip install --no-deps "better-actuator-models @ git+https://github.com/Rhoban/bam.git@7aa9bb8c2d6d926fb60972e3de121893a3d7d6ec"
```

Set `MICRODUCK_RL_DIR` if the clone lives somewhere else. On Windows the runner works natively:
it supplies empty stand-ins for the two Unix-only modules that upstream's `infer_policy.py` imports
for its keyboard reader.

## Run

```sh
uv run --no-sync pytest                              # tests (the simulation tests need step 1 and 2)
uv run --no-sync python scripts/gate0_reproduce.py   # GATE 0 report
uv run --no-sync joint-health run --squat --friction left_knee=3 --out runs/worn.npz
```

Raw runs go to `runs/` as compressed `.npz` files and are not kept in Git. `results/` holds the
small summaries that the scripts write.

## Licences

This project is Apache-2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE)). It loads
`pollen-robotics/microduck_rl` (Apache-2.0 code and MJCF) and `Rhoban/bam` (Apache-2.0) at run time
and copies neither. The STL meshes of `microduck_rl` are CC BY-NC-SA 4.0 and are not redistributed
here. This is an independent project, not affiliated with Pollen Robotics.
