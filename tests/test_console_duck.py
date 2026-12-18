"""The console's 3D duck: every upstream visual mesh drawn, posed from the stream (meshes read at run time)."""

import numpy as np
import pytest

pytestmark = pytest.mark.sim

pv = pytest.importorskip("pyvista")
mujoco = pytest.importorskip("mujoco")

from joint_health.console import duck  # noqa: E402


@pytest.fixture(scope="module")
def scene():
    try:
        model = duck.load_model()
    except FileNotFoundError as error:
        pytest.skip(str(error))
    pl = pv.Plotter(off_screen=True, window_size=(320, 240))
    yield duck.DuckScene(pl, model)
    pl.close()


def _home_pose(model):
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    return {"body_pos": data.xpos.tolist(), "body_quat": data.xquat.tolist()}, \
        [model.body(b).name for b in range(model.nbody)]


def test_every_visual_mesh_geom_gets_one_actor(scene):
    model = scene.model
    visual = [g for g in range(model.ngeom)
              if model.geom_group[g] == duck.VISUAL_GROUP and model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH]
    assert len(visual) > 0
    assert len(scene.actors) == len(visual)
    assert sorted(g["geom"] for g in scene.geoms) == visual


def test_quaternion_matrix_matches_mujoco():
    q = np.array([0.8, 0.2, -0.3, 0.4])
    q /= np.linalg.norm(q)
    ref = np.zeros(9)
    mujoco.mju_quat2Mat(ref, q)
    assert np.allclose(duck.quat_matrix((1, 2, 3), q)[:3, :3], ref.reshape(3, 3))


def test_moving_every_body_by_one_metre_moves_every_actor_by_one_metre(scene):
    pose, bodies = _home_pose(scene.model)
    scene.set_pose(pose, bodies)
    before = {name: np.array(a.GetBounds()) for name, a in scene.actors.items()}
    moved = dict(pose, body_pos=[[x + 1.0, y, z] for x, y, z in pose["body_pos"]])
    step = scene.set_pose(moved, bodies)
    assert np.allclose(step, [1.0, 0.0])
    for name, actor in scene.actors.items():
        shift = np.array(actor.GetBounds()) - before[name]
        assert np.allclose(shift, [1, 1, 0, 0, 0, 0], atol=1e-6), name


def test_the_duck_stands_on_the_floor_at_home(scene):
    pose, bodies = _home_pose(scene.model)
    scene.set_pose(pose, bodies)
    xmin, xmax, ymin, ymax, zmin, zmax = scene.subject_bounds()
    assert zmin < 0.0 + 0.02 and 0.2 < zmax < 0.4      # feet near z = 0, head about 0.27 m up
    pts = scene.sample_points()
    assert pts[:, 2].min() >= zmin - 1e-6 and pts[:, 2].max() <= zmax + 1e-6


def test_meshes_are_not_in_this_repository():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    tracked = [p for p in root.rglob("*") if p.suffix.lower() in (".stl", ".obj") and ".venv" not in p.parts]
    assert tracked == []
