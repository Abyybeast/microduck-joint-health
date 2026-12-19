"""Export the Microduck for the cel-shaded explainer: its visual meshes and one walking clip.

Run it in the joint-health repo's environment:

    uv run --project <joint-health repo> python export_duck.py --out <cel project>/episode/assets

Meshes: Pollen Robotics, microduck_rl, CC BY-NC-SA 4.0. They are read from the local clone, decimated
and written to --out, which must be outside the joint-health repository (PLAN.md section 10). The film
credits them on screen.

Motion: this project's own simulation, the GATE 3 walk setup (velstand v11, command 0.3 m/s, BAM
command delay on). The slow drift of the trunk (a 1.5 s centred mean of its position and heading) is
taken out so the duck walks in place on a treadmill; its sway, bob and every joint stay as simulated.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pyvista as pv

from joint_health import policies
from joint_health import sim_runner as sr
from joint_health.console import duck

C = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])  # MuJoCo z-up -> three.js y-up (a proper rotation)
SERVO_MATERIALS = ("xl330_pg_material", "xl330_mg_material")
FOLLOW = ("right_ankle", "right_knee", "left_ankle", "left_knee")


def quat_to_mat(q: np.ndarray) -> np.ndarray:
    """(n, 4) MuJoCo quaternions (w, x, y, z) -> (n, 3, 3) rotation matrices."""
    w, x, y, z = (q[:, i] for i in range(4))
    return np.stack([
        np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
        np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
        np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1),
    ], -2)


def mat_to_quat_xyzw(m: np.ndarray) -> np.ndarray:
    """(n, 3, 3) rotation matrices -> (n, 4) quaternions in three.js order (x, y, z, w), sign kept continuous."""
    out = np.zeros((len(m), 4))
    for i, r in enumerate(m):
        tr = r[0, 0] + r[1, 1] + r[2, 2]
        if tr > 0:
            s = math.sqrt(tr + 1.0) * 2
            q = [(r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s, 0.25 * s]
        elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
            s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
            q = [0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s, (r[2, 1] - r[1, 2]) / s]
        elif r[1, 1] > r[2, 2]:
            s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
            q = [(r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s, (r[0, 2] - r[2, 0]) / s]
        else:
            s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
            q = [(r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s, (r[1, 0] - r[0, 1]) / s]
        q = np.array(q)
        if i and np.dot(q, out[i - 1]) < 0:
            q = -q
        out[i] = q / np.linalg.norm(q)
    return out


def centred_mean(x: np.ndarray, n: int) -> np.ndarray:
    """Centred moving mean over n samples along axis 0, edges padded with the end values."""
    pad = n // 2
    xp = np.concatenate([np.repeat(x[:1], pad, 0), x, np.repeat(x[-1:], pad, 0)])
    k = np.ones(n) / n
    return np.stack([np.convolve(xp[:, j], k, mode="valid")[: len(x)] for j in range(x.shape[1])], 1)


def record(seconds: float, vx: float, seed: int, rate: float):
    scenario = sr.Scenario(name="cel-walk", duration_s=0.0, policy=str(policies.policy_path("velstand.onnx")),
                           command=(vx, 0.0, 0.0), command_delay=True, seed=seed)
    session = sr.Session(scenario)
    model, data = session.model, session.data
    every = round(1.0 / (rate * scenario.timestep))
    if abs(every * scenario.timestep * rate - 1.0) > 1e-9:
        raise SystemExit(f"rate {rate} Hz is not a whole number of {scenario.timestep} s steps")
    geoms = duck.visual_geoms(model)
    bodies = sorted({g["body"] for g in geoms}, key=lambda n: model.body(n).id)
    bid = [model.body(n).id for n in bodies]
    jid = [model.joint(n).id for n in FOLLOW]
    pos, quat, anchors = [], [], []
    trunk = model.body("trunk_base").id
    for k in range(int(round(seconds / scenario.timestep)) + 1):
        if k % every == 0:
            pos.append(data.xpos[bid].copy())
            quat.append(data.xquat[bid].copy())
            anchors.append(data.xanchor[jid].copy())
            up = quat_to_mat(data.xquat[trunk][None])[0][:, 2]
            if up[2] < math.cos(math.radians(60)):
                raise SystemExit(f"the duck fell at t = {k * scenario.timestep:.2f} s")
        session.step()
    return model, geoms, bodies, np.array(pos), np.array(quat), np.array(anchors)


def to_treadmill(pos, quat, anchors, bodies, rate, window_s):
    """Take out the trunk's slow drift: positions and rotations in a frame that follows its mean path."""
    t_i = bodies.index("trunk_base")
    xy = pos[:, t_i, :2]
    fwd = quat_to_mat(quat[:, t_i])[:, :, 0]
    yaw = np.unwrap(np.arctan2(fwd[:, 1], fwd[:, 0]))
    n = int(round(window_s * rate)) | 1
    lp = centred_mean(np.c_[xy, yaw], n)
    c, s = np.cos(-lp[:, 2]), np.sin(-lp[:, 2])
    rz = np.zeros((len(lp), 3, 3))
    rz[:, 0, 0], rz[:, 0, 1], rz[:, 1, 0], rz[:, 1, 1], rz[:, 2, 2] = c, -s, s, c, 1.0
    off = np.c_[lp[:, :2], np.zeros(len(lp))]
    p_local = np.einsum("tij,tbj->tbi", rz, pos - off[:, None, :])
    a_local = np.einsum("tij,tbj->tbi", rz, anchors - off[:, None, :])
    r_local = np.einsum("tij,tbjk->tbik", rz, quat_to_mat(quat.reshape(-1, 4)).reshape(len(quat), -1, 3, 3))
    step = np.diff(lp[:, :2], axis=0)
    heading = np.c_[np.cos(lp[:-1, 2]), np.sin(lp[:-1, 2])]
    speed = float(np.mean(np.sum(step * heading, axis=1)) * rate)
    return p_local, r_local, a_local, speed


def mesh_pack(geoms, budget: int, min_size: float):
    """Decimate every visual geom into its body frame; tiny parts (screws, small bearings) are left out."""
    kept, dropped = [], []
    for g in geoms:
        v = (g["local"][:3, :3] @ g["vertices"].T).T + g["local"][:3, 3]
        size = float(np.linalg.norm(v.max(0) - v.min(0)))
        (kept if size >= min_size else dropped).append((g, v, size))
    polys = []
    for g, v, size in kept:
        poly = pv.PolyData(v, np.hstack([np.full((len(g["faces"]), 1), 3), g["faces"]]).ravel()).clean()
        polys.append((g, poly, size))
    area = np.array([p.area for _, p, _ in polys])
    share = np.sqrt(area) / np.sqrt(area).sum()
    parts = []
    for (g, poly, size), sh in zip(polys, share):
        target = int(max(160, budget * sh))
        if poly.n_cells > target:
            poly = poly.decimate(1.0 - target / poly.n_cells)
        poly = poly.compute_normals(split_vertices=True, feature_angle=38.0, consistent_normals=False,
                                    auto_orient_normals=False, cell_normals=False, point_normals=True)
        tri = poly.faces.reshape(-1, 4)[:, 1:]
        pts = np.asarray(poly.points, np.float32)
        nrm = np.asarray(poly.point_data["Normals"], np.float32)   # one normal per vertex, not per triangle
        if nrm.shape != pts.shape or tri.max() >= len(pts):
            raise SystemExit(f"{g['name']}: {len(pts)} vertices, {len(nrm)} normals, max index {tri.max()}")
        parts.append({"geom": g, "points": pts, "normals": nrm, "tris": tri.astype(np.uint32), "size": size})
    return parts, dropped


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--seconds", type=float, default=56.0, help="simulated time to record [s]")
    ap.add_argument("--skip", type=float, default=4.0, help="start transient left out [s]")
    ap.add_argument("--vx", type=float, default=0.3, help="walking command [m/s] (GATE 3 walk: 0.3)")
    ap.add_argument("--seed", type=int, default=2071, help="seed of the BAM command delay draws")
    ap.add_argument("--rate", type=float, default=100.0, help="samples per second in the clip")
    ap.add_argument("--window", type=float, default=1.5, help="drift filter window [s]")
    ap.add_argument("--budget", type=int, default=150000, help="triangles for the whole duck")
    ap.add_argument("--min-size", type=float, default=0.009, help="parts smaller than this are left out [m]")
    a = ap.parse_args()
    out = a.out.resolve()
    if any(p.name == "microduck-joint-health" and (p / "PLAN.md").exists() for p in [out, *out.parents]):
        raise SystemExit("--out is inside the joint-health repo: the meshes must not go there (PLAN.md section 10)")
    out.mkdir(parents=True, exist_ok=True)

    model, geoms, bodies, pos, quat, anchors = record(a.seconds, a.vx, a.seed, a.rate)
    p, r, anc, speed = to_treadmill(pos, quat, anchors, bodies, a.rate, a.window)
    i0 = int(round(a.skip * a.rate))
    p, r, anc = p[i0:], r[i0:], anc[i0:]
    nt, nb = p.shape[:2]
    p3 = np.einsum("ij,tbj->tbi", C, p)
    r3 = np.einsum("ij,tbjk->tbik", C, r)
    q3 = np.stack([mat_to_quat_xyzw(r3[:, b]) for b in range(nb)], 1)
    a3 = np.einsum("ij,tbj->tbi", C, anc)
    motion = np.concatenate([p3, q3], axis=2).astype(np.float32)  # (t, body, 7): px py pz qx qy qz qw
    (out / "walk.bin").write_bytes(motion.tobytes())

    parts, dropped = mesh_pack(geoms, a.budget, a.min_size)
    # where each XL330 housing sits in the first frame, so the film can find the ankle and knee servos
    home_world = {b: (r[0, i], p[0, i]) for i, b in enumerate(bodies)}
    blob, header = bytearray(), []
    for part in parts:
        g = part["geom"]
        entry = {"name": g["name"], "body": bodies.index(g["body"]), "material": g["material"],
                 "rgba": [round(c, 4) for c in g["rgba"]], "size_m": round(part["size"], 4)}
        for key, arr in (("pos", part["points"]), ("nrm", part["normals"]), ("idx", part["tris"])):
            entry[key] = [len(blob), int(arr.size)]
            blob += arr.tobytes()
        if g["material"] in SERVO_MATERIALS:
            rot, tr = home_world[g["body"]]
            centre = rot @ part["points"].mean(0) + tr
            entry["centre0"] = centre.tolist()
        header.append(entry)
    (out / "duck.bin").write_bytes(bytes(blob))

    names = list(FOLLOW)
    meta = {
        "source": "meshes: Pollen Robotics, microduck_rl, CC BY-NC-SA 4.0 (decimated); motion: joint-health sim, "
                  f"velstand v11, walk {a.vx} m/s, BAM command delay, seed {a.seed}",
        "rate": a.rate, "frames": nt, "bodies": bodies, "speed_m_s": round(speed, 4),
        "follow": names, "follow_frames": a3.astype(np.float32).round(5).tolist(),
        "geoms": header,
        "dropped": [{"name": g["name"], "size_m": round(s, 4)} for g, _, s in dropped],
    }
    (out / "duck.json").write_text(json.dumps(meta, separators=(",", ":")))

    tris = sum(int(pt["tris"].shape[0]) for pt in parts)
    allv = np.concatenate([(r[0, bodies.index(pt["geom"]["body"])] @ pt["points"].T).T
                           + p[0, bodies.index(pt["geom"]["body"])] for pt in parts])
    print(f"bodies {nb}, kept geoms {len(parts)}, dropped {len(dropped)}, triangles {tris}")
    print(f"frames {nt} at {a.rate:g} Hz ({nt / a.rate:.1f} s), mean forward speed {speed:.3f} m/s")
    print("duck bounds in the first frame [m] (x fwd, y left, z up):",
          np.round(allv.min(0), 3).tolist(), np.round(allv.max(0), 3).tolist())
    rel = a3 - a3.mean(0)
    for k, n in enumerate(names):
        print(f"{n}: mean three.js {np.round(a3[:, k].mean(0), 3).tolist()} m, range x "
              f"{rel[:, k, 0].min():+.3f}..{rel[:, k, 0].max():+.3f}, y {rel[:, k, 1].min():+.3f}..{rel[:, k, 1].max():+.3f}")
    print("servo housings:", sum(1 for h in header if "centre0" in h))
    print("sizes: duck.bin", round(len(blob) / 1e6, 2), "MB, walk.bin", round(motion.nbytes / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
