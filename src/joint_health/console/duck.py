"""The duck in the console's 3D view: the upstream visual meshes, posed from the live stream.

The meshes are read at run time from the local microduck_rl clone and never copied into this
repository: they are Pollen Robotics' work under CC BY-NC-SA 4.0 (PLAN.md section 10), so the view
carries the credit line ``CREDIT``. Each visual geom (group 2) is one actor; its ``user_matrix`` is
its body's pose from the stream times the geom's fixed pose in that body.
"""

from __future__ import annotations

import numpy as np

from .. import sim_runner as sr

VISUAL_GROUP = 2
CREDIT = "Duck meshes: Pollen Robotics, CC BY-NC-SA 4.0, loaded from the local microduck_rl clone"
LICENCE_URL = "https://creativecommons.org/licenses/by-nc-sa/4.0/"


def load_model():
    """The upstream scene, compiled from the local clone (the same file the simulation runs)."""
    import mujoco

    return mujoco.MjModel.from_xml_path(str(sr.upstream_dir() / sr.SCENE))


def quat_matrix(pos, quat) -> np.ndarray:
    """4 x 4 transform from a position and a MuJoCo quaternion (w, x, y, z)."""
    w, x, y, z = (float(q) for q in quat)
    n = w * w + x * x + y * y + z * z
    s = 2.0 / n if n > 0 else 0.0
    m = np.eye(4)
    m[:3, :3] = [[1 - s * (y * y + z * z), s * (x * y - z * w), s * (x * z + y * w)],
                 [s * (x * y + z * w), 1 - s * (x * x + z * z), s * (y * z - x * w)],
                 [s * (x * z - y * w), s * (y * z + x * w), 1 - s * (x * x + y * y)]]
    m[:3, 3] = [float(p) for p in pos]
    return m


def visual_geoms(model) -> list[dict]:
    """Every visual mesh geom: name, body, vertices and triangles in the geom frame, colour, pose in the body."""
    import mujoco

    out = []
    for g in range(model.ngeom):
        if model.geom_group[g] != VISUAL_GROUP or model.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        mesh = int(model.geom_dataid[g])
        va, vn = int(model.mesh_vertadr[mesh]), int(model.mesh_vertnum[mesh])
        fa, fn = int(model.mesh_faceadr[mesh]), int(model.mesh_facenum[mesh])
        mat = int(model.geom_matid[g])
        rgba = model.mat_rgba[mat] if mat >= 0 else model.geom_rgba[g]
        out.append({
            "geom": g, "name": model.geom(g).name or f"geom {g}",
            "body": model.body(int(model.geom_bodyid[g])).name,
            "material": model.material(mat).name if mat >= 0 else "",
            "vertices": np.array(model.mesh_vert[va:va + vn], dtype=float),
            "faces": np.array(model.mesh_face[fa:fa + fn], dtype=np.int64),
            "rgba": tuple(float(c) for c in rgba),
            "local": quat_matrix(model.geom_pos[g], model.geom_quat[g]),
        })
    return out


def _poly(vertices, faces):
    import pyvista as pv

    return pv.PolyData(vertices, np.hstack([np.full((len(faces), 1), 3, np.int64), faces]).ravel())


class DuckScene:
    """Owns the duck's actors in a PyVista plotter and poses them from the stream."""

    def __init__(self, plotter, model=None):
        import pyvista as pv

        self.pl = plotter
        self.model = model if model is not None else load_model()
        self.geoms = visual_geoms(self.model)
        self.actors: dict[str, object] = {}
        self._body_of: dict[str, str] = {}
        for g in self.geoms:
            r, gr, b, a = g["rgba"]
            actor = self.pl.add_mesh(_poly(g["vertices"], g["faces"]), color=(r, gr, b), opacity=a,
                                     smooth_shading=True, split_sharp_edges=True, feature_angle=35,
                                     specular=0.25, specular_power=20, ambient=0.2, diffuse=0.85)
            self.actors[g["name"]] = actor
            self._body_of[g["name"]] = g["body"]
        # floor: drawn for context, not part of the robot (a 1 m grid every 50 mm around the duck)
        self.floor = self.pl.add_mesh(pv.Plane(i_size=1.0, j_size=1.0, i_resolution=20, j_resolution=20),
                                      style="wireframe", color="#d6d0c8", line_width=1, lighting=False)
        self.trunk_xy = np.zeros(2)
        self.body_world: dict[str, np.ndarray] = {}
        # a few hundred vertices per body, in the body frame: the view projects them to find the robot on screen
        self._samples: dict[str, np.ndarray] = {}
        for g in self.geoms:
            v = g["vertices"][:: max(1, len(g["vertices"]) // 150)]
            in_body = (g["local"] @ np.c_[v, np.ones(len(v))].T).T
            prev = self._samples.get(g["body"])
            self._samples[g["body"]] = in_body if prev is None else np.vstack([prev, in_body])

    def sample_points(self) -> np.ndarray:
        """(n, 3) world points spread over every visual mesh, at the last pose (the home pose before one)."""
        out = []
        for body, pts in self._samples.items():
            world = self.body_world.get(body, np.eye(4))
            out.append((world @ pts.T).T[:, :3])
        return np.vstack(out)

    def subject_bounds(self) -> tuple[float, ...]:
        """(xmin, xmax, ymin, ymax, zmin, zmax) of the duck's actors only (the floor left out)."""
        lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
        for a in self.actors.values():
            b = np.array(a.GetBounds(), float)
            lo, hi = np.minimum(lo, b[0::2]), np.maximum(hi, b[1::2])
        return (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])

    def set_pose(self, pose: dict, bodies: list[str]) -> np.ndarray:
        """Place every actor from a streamed pose; bodies are the stream's body names in order.

        Returns the trunk's move in x and y since the last pose, so the view can follow it.
        """
        self.body_world = {name: quat_matrix(p, q)
                           for name, p, q in zip(bodies, pose["body_pos"], pose["body_quat"])}
        for g in self.geoms:
            world = self.body_world.get(g["body"])
            if world is not None:
                self.actors[g["name"]].user_matrix = world @ g["local"]
        trunk = self.body_world.get("trunk_base")
        moved = np.zeros(2)
        if trunk is not None:
            xy = trunk[:2, 3].copy()
            moved = xy - self.trunk_xy
            self.trunk_xy = xy
            # the floor grid moves in whole cells, so it stays under the duck and still reads as fixed ground
            self.floor.position = (round(xy[0] / 0.05) * 0.05, round(xy[1] / 0.05) * 0.05, 0.0)
        return moved
