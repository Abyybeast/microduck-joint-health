# joint_health: the Python package

A run goes through the modules in this order: the simulation makes the robot walk, the motor and heat
models turn its motion into currents and temperatures, the sensor model keeps only what the real
robot can read, and the detectors decide from that alone.

## Simulation

| Module | What it does |
|---|---|
| [`sim_runner.py`](sim_runner.py) | A headless run of the upstream robot model with the BAM servo models, in one of two modes: open loop on a virtual gantry that keeps the trunk upright without carrying weight (standing or a squat), or driven by an upstream ONNX policy with no gantry. Either mode can add upstream's BAM command delay, drawn from a seed. |
| [`policies.py`](policies.py) | Downloads a policy of the pinned upstream set and checks its sha256. |
| [`motor.py`](motor.py) | Phase current, supply current and winding heat of each servo motor. |
| [`thermal.py`](thermal.py) | One heat node per servo (PLAN.md section 4), solved exactly for a heat held over each sample, with its energy balance and the time left before the 70 °C limit. |
| [`gait.py`](gait.py) | Travel, turning, tilt and falls, from the trunk motion. |
| [`golden.py`](golden.py) | Three short runs whose recorded arrays must stay bit for bit the same. |

## Faults and the run set

| Module | What it does |
|---|---|
| [`faults.py`](faults.py) | The five faults of PLAN.md section 5: overload, friction, jam, backlash, poor cooling. |
| [`dataset.py`](dataset.py) | The M3 run set: run specifications, the tuning/test split, the spread between robots (room temperature, friction, heat values), and the simulation of one run. |

## What the robot sees, and the detectors

| Module | What it does |
|---|---|
| [`sensors.py`](sensors.py) | The bus signals the robot reads, at the servo's own rates and resolutions. |
| [`detectors.py`](detectors.py) | The three detectors: a plain temperature alarm (baseline), left/right symmetry, and the model residual. |
| [`pipeline.py`](pipeline.py) | From a run on disk to what the detectors see and what the scoring knows. |
| [`tuning.py`](tuning.py) | Sets the alarm thresholds on the tuning runs. |
| [`evaluate.py`](evaluate.py) | Metrics and tables for the gate reports. |

## Screens and command line

| Module | What it does |
|---|---|
| [`live/`](live/) | One simulation stepped in real time and streamed over a WebSocket to the two screens below, on `127.0.0.1:8770` by default. |
| [`web/`](web/) | The live web page: Interactive and Report tabs. |
| [`console/`](console/) | The desktop monitoring console (PySide6 and VTK). |
| [`cli.py`](cli.py) | The `joint-health` command: `run`, `fetch-policy`, `live` and `console`. |

The tests for each module are in [`tests/`](../../tests/); the scripts that use them are listed in
[`scripts/`](../../scripts/).
