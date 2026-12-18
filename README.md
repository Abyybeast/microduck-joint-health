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
In all six probe cases the knee heat is at most 3.1% from the plan (the criterion is 15% for the
healthy squat). The left/right ratio is within 2% of the plan, except with friction x5: 0.56 here
against 0.53 (+5%). Heat in that table is copper loss only, `(motor torque / kt)^2 * R`.

Three things in that report limit what the numbers mean:

- The probe squat is not a steady exercise. Left knee travel per 1 s cycle is 0.42 rad in the first
  cycle (the command is 0.4 rad), 0.17 rad in the seventh, and below 0.04 rad from t = 7 s on, while
  the duck keeps sinking. For 15 of the 20 s in the 2 s to 22 s window the knees hold a sinking
  crouch, and the mean heat is the mean of that transient.
- With friction x2, x3 or x5 on the left knee, that knee moves 0.004 to 0.007 rad per cycle on
  average from t = 2 s. The lower heat of the worn knee in those rows comes with a knee that is
  stuck.
- At +200 g the shanks rest on the floor and take 12.5% of the vertical force over the window. The
  gantry carries no weight, but it pushes the trunk sideways with up to 2.0 N (3.5 N at +200 g), and
  in the crouch of a 60 s run it holds the trunk with 0.59 N m on average at a tilt of up to 18.1
  degrees.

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
