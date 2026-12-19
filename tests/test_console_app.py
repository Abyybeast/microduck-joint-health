"""The console window, offscreen: operator view, commands with acks, and what it shows before data exists."""

import os

import pytest

pytestmark = pytest.mark.sim

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyvista")

from joint_health.console import app as console_app  # noqa: E402
from joint_health.live import server  # noqa: E402
from joint_health.live.session import LiveSession  # noqa: E402


class FakeLink:
    """Records what the window sends; the test feeds the server's messages in by hand."""

    def __init__(self):
        import queue

        self.inbox = queue.Queue()
        self.sent = []

    def send(self, message):
        self.sent.append(message)
        return len(self.sent)

    def stop(self):
        pass


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def controller():
    try:
        return server.Controller(LiveSession({"mode": "gantry_hold"}))
    except FileNotFoundError as error:
        pytest.skip(str(error))


def _window(qapp, controller, operator_view, speed=2.0):
    link = FakeLink()
    w = console_app.Console(link, url="http://localhost:8770/", operator_view=operator_view)
    controller.speed = speed
    link.inbox.put(controller.init())
    w.pump()
    return w, link


def test_operator_view_hides_the_simulation_only_controls(qapp, controller):
    w, _ = _window(qapp, controller, operator_view=True)
    assert w.fault_card.isHidden()
    assert w.speed_row.isHidden()
    w.close()


def test_operator_view_sets_real_time_on_connect(qapp, controller):
    w, link = _window(qapp, controller, operator_view=True, speed=2.0)
    assert {"type": "speed", "value": 1.0} in [{k: m[k] for k in ("type", "value") if k in m} for m in link.sent]
    w.close()


def test_the_full_view_keeps_the_speed_and_shows_the_simulation_controls(qapp, controller):
    w, link = _window(qapp, controller, operator_view=False, speed=2.0)
    assert not w.fault_card.isHidden() and not w.speed_row.isHidden()
    assert not [m for m in link.sent if m["type"] == "speed"]
    w.close()


def test_kpis_show_a_dash_until_the_five_second_window_is_full(qapp, controller):
    w, _ = _window(qapp, controller, operator_view=False)
    w.refresh(force=True)
    assert w.k_heat.value.text() == "–"
    assert w.k_tilt.value.text() == "–"
    w.close()


def test_joints_page_and_callouts_show_the_model_temperature(qapp, controller):
    w, link = _window(qapp, controller, operator_view=False)
    headers = [w.t_joints.horizontalHeaderItem(c).text() for c in range(w.t_joints.columnCount())]
    assert {"Temp. (°C)", "Steady state 5 s (°C)", "Time to limit"} <= set(headers)
    controller.clients = 1
    controller.live.advance_steps(200)
    link.inbox.put(controller.flush())
    w.pump()
    w.refresh(force=True)
    w._update_callouts()
    knee = next(c for c in w.view.callouts if c["title"] == "Left knee")
    assert knee["unit"].startswith("°C") and knee["value"] == f"{w.feed.last_row['T_left_knee']:.1f}"
    assert w.k_temp.value.text() == f"{w.feed.hottest()[1]:.1f}"
    w.close()


def test_every_command_shows_its_acknowledge(qapp, controller):
    w, link = _window(qapp, controller, operator_view=False)
    ident = w.command({"type": "pause", "value": True}, "Pause")
    assert ident == len(link.sent)
    link.inbox.put({"type": "ack", "id": ident, "command": "pause", "ok": False, "text": "not now"})
    w.pump()
    assert "Pause" in w.ack_label.text() and "not now" in w.ack_label.text()
    w.close()


def test_the_3d_view_draws_the_duck_with_callouts_for_the_leg_joints(qapp, controller):
    w, _ = _window(qapp, controller, operator_view=False)
    w.resize(1400, 860)
    w.show()
    qapp.processEvents()
    w.refresh(force=True)
    w.view.render()
    assert w.view.img is not None
    assert len(w.view.callouts) == 6
    w.view.repaint()
    rect = w.view.robot_rect()
    for card in w.view.card_rects:                 # no card covers the duck
        assert not card.intersects(rect), (card, rect)
    w.close()


def test_the_recorder_writes_numbered_frames_of_the_whole_window(qapp, controller, tmp_path):
    from PySide6.QtGui import QImage

    w, _ = _window(qapp, controller, operator_view=True)
    w.resize(1280, 800)
    w.show()
    qapp.processEvents()
    rec = console_app.Recorder(w, tmp_path / "frames", fps=10, seconds=0.3)
    while rec.grab_frame():                         # what the timer calls, here back to back
        pass
    frames = sorted((tmp_path / "frames").glob("frame_*.png"))
    assert [f.name for f in frames] == ["frame_00000.png", "frame_00001.png", "frame_00002.png"]
    sizes = {(QImage(str(f)).width(), QImage(str(f)).height()) for f in frames}
    assert sizes == {(w.width(), w.height())}
    w.close()
