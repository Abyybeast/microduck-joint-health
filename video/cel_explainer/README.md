# Cel-shaded explainer (vertical video)

A short vertical film (9:16) that explains the project with the real Microduck walking on a treadmill.
Everything in the picture is drawn in code with three.js in headless Chromium: no generated or stock
footage.

## What is here

| File | What it does |
|---|---|
| `export_duck.py` | Writes the Microduck's visual meshes and one simulated walking clip for the film. Runs in this repo's environment and refuses an output folder inside this repo. |
| `episode/script.json` | The narration, one line per idea. |
| `episode/cues.json` | Which spoken word starts each change in the picture. |
| `episode/scene.js` | The 3D scene and the camera. Every frame is a pure function of time, so two machines draw the same frame. |
| `episode/sfx.json` | The sound effects, one per cue. |

## What is not here

- The meshes and the motion clip (`episode/assets/`). The meshes belong to Pollen Robotics (microduck_rl,
  CC BY-NC-SA 4.0) and PLAN.md keeps them out of this repo. `export_duck.py` makes them again from the
  local upstream clone.
- The render kit (engine, voice, sound mix, render and farm tools). It comes from the
  cel-shaded-3d-explainer skill.
- The voice, the sound mix and the film itself.

## Rebuild

1. Copy the kit to a work folder outside this repo and put `episode/` from here into it.
2. Export the duck and the walk:

   ```
   uv run --project <this repo> python video/cel_explainer/export_duck.py --out <work folder>/episode/assets
   ```

3. In the work folder: `python tools/voice.py` (narration and word timing), `python tools/audio.py`
   (sound mix), `node tools/render.mjs --w 540 --stills <times>` to check frames, then the full render:
   `node tools/farm.mjs --name <film> --fps 120` on two machines, or `node tools/render.mjs` on one.

## Numbers on screen

| On screen | Source |
|---|---|
| 11/150 faults caught by the plain 60 °C alarm | `results/gate3/summary.json`, `baseline_detected` |
| 90/150 faults caught by the model-based detector | `results/gate3/summary.json`, `residual_detected` |
| 20 false alarms in 12 hours | `results/gate3/investigation.md` (20 in 12.4 h) |
| Limit: 1 false alarm every 2 h | PLAN.md, GATE 3 (0.5 per hour) |
| Alarm 11 min after the fault, ankle still at 26 °C | `site/data/test-071-walk-poor_cooling.json` from `scripts/m4_export.py` |

## What the film simplifies

- The meshes are decimated, and parts smaller than 9 mm (screws, small bearings) are left out
  (`--budget` and `--min-size` in `export_duck.py`).
- The duck walks in place: the slow drift of the trunk is taken out, and every joint moves as
  simulated. The clip uses the GATE 3 walk setup (command 0.3 m/s); `export_duck.py` prints the speed
  the duck actually reached.
- The see-through motor and its gears, the heat glow, the thermometer, the lamps and the log board are
  drawings of an idea, not parts of the robot. The heat values in the simulation are assumed, and the
  film says so.

## Licence

The film shows Pollen Robotics' Microduck meshes, modified (decimated and drawn in a toon style). The
film is therefore an adaptation and is shared under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) (non-commercial). It credits
Pollen Robotics and links https://github.com/pollen-robotics/microduck_rl on screen at the start and at
the end. The code in this folder is under the repository licence.
