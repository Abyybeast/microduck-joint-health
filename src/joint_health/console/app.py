"""Microduck Joint Health console: a desktop monitor for the 15 servos of the simulated duck.

    joint-health console [--operator-view] [--port 8770] [--screenshot PNG] [--record DIR]

Pages: Overview (the duck in 3D with a callout per weight-bearing leg joint, run control, KPIs,
events), Joints (all 15 servos, charts of the selected one), Events (every event, filter, CSV).
It joins the live server on the port when one runs, else starts it in this process, so the web
page and this console show the same run. A worker thread holds the websocket (``link.Link``);
this window reads its queue on a 30 ms timer and never waits on the network.

``--operator-view`` hides what only the simulation has (simulation speed, fault injection) and
sets the speed to real time, so the run time on screen is wall time.
"""

from __future__ import annotations

import csv
import logging
import math
import queue
import sys
import time
from pathlib import Path

import pyvista as pv
from PySide6.QtCore import QLocale, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import theme as T
from .duck import CREDIT, LICENCE_URL, DuckScene
from .feed import CALLOUT_JOINTS, Feed
from .widgets import Bar, Card, Chart, EventList, InfoRow, KpiCard, Segmented, View3D, muted, shadow

log = logging.getLogger("joint_health.console")

APP_NAME = "Microduck Joint Health"
APP_USER_MODEL_ID = "MicroduckJointHealth.Console"
AUTHOR = "Afif"
SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0)
MODE_TEXT = {"policy": "Walking policy", "gantry_hold": "Gantry, hold home pose", "gantry_squat": "Gantry, squat"}
SEQ_SHORT = {"stand": "Stand 10 s", "walk": "Walk 0.3 m/s, 20 s", "turn_left": "Turn left 1.0 rad/s, 10 s",
             "turn_right": "Turn right 1.0 rad/s, 10 s", "gate1_cycle": "GATE 1 cycle, 30 s"}
SEQ_CHIP = {"stand": "Stand", "walk": "Walk", "turn_left": "Turn L", "turn_right": "Turn R", "gate1_cycle": "GATE 1"}
FALL_TILT_DEG = 60.0     # upstream velstand bench (the live params table cites it)
OFF_FEET_LIMIT = 5.0     # % of the floor force, GATE 1
# view directions, from the duck to the camera (the duck faces +x)
VIEWS = {"iso": (0.55, -0.65, 0.35), "side": (0.0, -1.0, 0.12), "front": (1.0, 0.0, 0.12), "top": (0.0, 0.0, 1.0)}
COLOURS = ("#f26a1b", "#3b82c4", "#2e9e5b", "#8a5cc2", "#e0a320", "#1d1d1f")


def pretty(joint: str) -> str:
    return joint.replace("_", " ").capitalize()


def fmt(value, digits=2, dash="–") -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return dash
    return f"{value:.{digits}f}"


def duration_text(seconds, known: bool) -> str:
    """Time to the limit: "–" before the 5 s window is full, "never" when the steady state stays under it."""
    if not known:
        return "–"
    if seconds is None:
        return "never"
    if seconds <= 0:
        return "past it"
    return f"{seconds:.0f} s" if seconds < 600 else f"{seconds / 60:.1f} min"


def logo_pixmap(size=30) -> QPixmap:
    """The console's logo: an orange tile with a white joint ring and an orange axle."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(T.ACCENT))
    p.drawRoundedRect(0, 0, size, size, size * 0.27, size * 0.27)
    p.setBrush(QColor("white"))
    p.drawEllipse(size * 0.2, size * 0.2, size * 0.6, size * 0.6)
    p.setBrush(QColor(T.ACCENT))
    p.drawEllipse(size * 0.37, size * 0.37, size * 0.26, size * 0.26)
    p.setBrush(QColor("white"))
    p.drawRect(size * 0.47, size * 0.06, size * 0.06, size * 0.16)
    p.end()
    return pm


def table(headers) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    t.setFocusPolicy(Qt.NoFocus)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    h.setStretchLastSection(True)
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    return t


def cell(text, align=Qt.AlignLeft, colour=None) -> QTableWidgetItem:
    it = QTableWidgetItem(str(text))
    it.setTextAlignment(align | Qt.AlignVCenter)
    if colour:
        it.setForeground(QColor(colour))
    return it


def style_plotter(pl: pv.Plotter):
    """Product-shot look: warm light background, three soft lights, anti-aliasing, ambient occlusion."""
    pl.set_background("#f1eee9", top="#fbfaf8")
    pl.remove_all_lights()
    pl.add_light(pv.Light(position=(2.5, -3.0, 4.0), focal_point=(0, 0, 0), intensity=0.85, light_type="scene light"))
    pl.add_light(pv.Light(position=(-3.0, 2.0, 2.5), focal_point=(0, 0, 0), intensity=0.35, light_type="scene light"))
    pl.add_light(pv.Light(position=(0.0, 0.0, 5.0), focal_point=(0, 0, 0), intensity=0.30, light_type="scene light"))
    try:
        pl.enable_anti_aliasing("ssaa")
        pl.enable_ssao(radius=0.012, bias=0.001, kernel_size=32, blur=True)   # radius ~5 % of the 0.27 m duck
    except Exception:  # noqa: BLE001 - older VTK
        pass


class Console(QMainWindow):
    def __init__(self, link, url: str, operator_view: bool = False, server_note: str = ""):
        super().__init__()
        self.link, self.url, self.operator_view, self.server_note = link, url, operator_view, server_note
        self.feed = Feed()
        self.pending: dict[int, str] = {}
        self._speed_forced = False
        self._pose_dirty = False
        self._last_render = 0.0
        self._last_refresh = 0.0
        self._events_shown = None
        self.selected = "left_knee"
        self.setWindowTitle(f"{APP_NAME}, live console (simulation)")
        self.setWindowIcon(QIcon(logo_pixmap(64)))
        self.resize(1500, 900)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(16, 10, 16, 4)
        lay.setSpacing(10)
        lay.addWidget(self._topbar())
        self.pages = QStackedWidget()
        lay.addWidget(self.pages, 1)
        for build in (self._page_overview, self._page_joints, self._page_events):
            page = build()
            page.setMinimumSize(1180, 640)
            sc = QScrollArea()
            sc.setWidget(page)
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.NoFrame)
            sc.setStyleSheet("QScrollArea { background: transparent; } "
                             "QScrollArea > QWidget > QWidget { background: transparent; }")
            self.pages.addWidget(sc)
        self.status_text = muted("", 8.5)
        self.statusBar().addWidget(self.status_text, 1)
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self._stop, context=Qt.ApplicationShortcut)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.pump)
        self.timer.start(30)
        self.refresh(force=True)

    # ------------------------------------------------------------------ layout
    def _topbar(self):
        bar = QFrame()
        bar.setObjectName("topbar")
        shadow(bar, 20, 3, 14)
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 7, 14, 7)
        h.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(30))
        brand = QLabel(APP_NAME)
        brand.setObjectName("brand")
        h.addWidget(logo)
        h.addWidget(brand)
        h.addSpacing(26)
        self.nav = []
        for i, name in enumerate(("Overview", "Joints", "Events")):
            b = QPushButton(name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, k=i: self.go(k))
            b.setMinimumWidth(QFontMetrics(T.font(10, 600)).horizontalAdvance(name) + 34)
            h.addWidget(b)
            self.nav.append(b)
        h.addStretch(1)
        self.sim_pill = QLabel("Simulation, not the real robot")
        self.sim_pill.setFont(T.font(9))
        self.sim_pill.setStyleSheet(f"background:{T.ACCENT_SOFT}; border-radius:11px; padding:4px 11px;")
        self.sim_pill.setToolTip("Every value here comes from the MuJoCo simulation with the BAM servo model.\n"
                                 "Temperature is a model: one thermal node per servo, heated by its copper and\n"
                                 "friction heat, with an assumed heat capacity and thermal resistance (PLAN.md\n"
                                 "section 4). The health score and the detector alarms come with milestone M3.")
        h.addWidget(self.sim_pill)
        h.addSpacing(6)
        self.link_pill = QPushButton()
        self.link_pill.setObjectName("pill")
        self.link_pill.setFocusPolicy(Qt.NoFocus)
        self.link_pill.setCursor(Qt.PointingHandCursor)
        self.link_pill.setToolTip("Open the web page of this run: drive the duck, inject faults, plots and the report")
        self.link_pill.clicked.connect(self.open_web)
        h.addWidget(self.link_pill)
        h.addSpacing(8)
        av = QLabel(AUTHOR[:1])
        av.setAlignment(Qt.AlignCenter)
        av.setFixedSize(30, 30)
        av.setStyleSheet(f"background:{T.INK}; color:white; border-radius:15px; font-weight:600; font-size:9pt;")
        h.addWidget(av)
        who = QLabel(AUTHOR)
        who.setFont(T.font(9.5))
        h.addWidget(who)
        return bar

    def go(self, k):
        for i, b in enumerate(self.nav):
            b.setChecked(i == k)
        self.pages.setCurrentIndex(k)
        self.refresh(force=True)

    def _page_overview(self):
        page = QWidget()
        g = QGridLayout(page)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(muted("Simulation   /   Microduck, 15 servos   /   Live run", 9))
        title = QLabel("Duck Overview")
        title.setFont(T.font(19, 500))
        head.addWidget(title)
        hrow = QHBoxLayout()
        hrow.addLayout(head)
        hrow.addStretch(1)
        self.chip_time = QLabel()
        self.chip_time.setStyleSheet(f"background:white; border:1px solid {T.LINE}; border-radius:10px; padding:6px 12px;")
        self.chip_time.setFont(T.font(9.5))
        hrow.addWidget(self.chip_time, 0, Qt.AlignBottom)
        g.addLayout(hrow, 0, 0)
        # hero: the duck
        hero = Card(pad=10)
        shadow(hero)
        self.plotter = pv.Plotter(off_screen=True, window_size=(1000, 620))
        style_plotter(self.plotter)
        self.scene = DuckScene(self.plotter)
        self.plotter.camera.focal_point = (0.0, 0.0, 0.13)
        self.plotter.camera.position = tuple(v * 1.2 + f for v, f in zip(VIEWS["iso"], (0.0, 0.0, 0.13)))
        self.plotter.camera.up = (0.0, 0.0, 1.0)
        self.plotter.camera.view_angle = 30
        self.view = View3D(self.plotter, self.scene.sample_points)
        hl = QHBoxLayout()
        hl.setSpacing(10)
        side = QVBoxLayout()
        side.setSpacing(8)
        self.view_btns = {}
        for key, text in (("iso", "3D"), ("side", "Side"), ("front", "Front"), ("top", "Top")):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setChecked(key == "iso")
            b.setFixedSize(54, 38)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            side.addWidget(b)
            self.view_btns[key] = b
        side.addStretch(1)
        side.addWidget(muted("drag to\nrotate,\nwheel to\nzoom", 7.5))
        hl.addLayout(side)
        hl.addWidget(self.view, 1)
        hero.body.addLayout(hl)
        credit = muted(f"{CREDIT}. Licence: {LICENCE_URL}", 7.5)
        credit.setToolTip("The meshes are read at run time from the microduck_rl clone on this computer and are\n"
                          "not part of this repository. Callouts: model temperature of the servo, its copper heat\n"
                          "over the last 1 s, and its torque.")
        hero.body.addWidget(credit)
        g.addWidget(hero, 1, 0)
        # KPIs, 5 s windows
        krow = QHBoxLayout()
        krow.setSpacing(10)
        self.k_heat = KpiCard("Leg copper heat", "W", "5 s mean, 10 leg servos")
        self.k_speed = KpiCard("Forward speed", "m/s", "5 s mean")
        self.k_turn = KpiCard("Turn rate", "rad/s", "5 s mean")
        self.k_tilt = KpiCard("Max tilt", "deg", f"last 5 s, falls at {FALL_TILT_DEG:.0f}", bar=True)
        self.k_feet = KpiCard("Off its feet", "%", f"last 1 s, limit {OFF_FEET_LIMIT:.0f} %", bar=True)
        self.k_ratio = KpiCard("Knee heat L/R", "", "5 s, copper, left / right")
        self.k_temp = KpiCard("Hottest servo", "°C", "model", bar=True)
        self.k_feet.setToolTip("Share of the floor contact force that goes through parts other than the feet,\n"
                               "over the last 1 s. GATE 1 counts a run with more than 5 % as off its feet.")
        self.k_temp.setToolTip("Model temperature of the hottest servo now. The mark on the bar is the firmware's\n"
                               "Temperature Limit(31). Heat capacity and thermal resistance are assumed values.")
        for k in (self.k_temp, self.k_heat, self.k_speed, self.k_turn, self.k_tilt, self.k_feet, self.k_ratio):
            shadow(k, 18, 3, 12)
            k.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)     # one height for the whole row
            krow.addWidget(k, 1)
        g.addLayout(krow, 2, 0)
        # right column
        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(self._control_card())
        right.addWidget(self._progress_card())
        self.fault_card = self._fault_card()
        right.addWidget(self.fault_card)
        ev = Card("Events")
        shadow(ev, 18, 3, 12)
        self.events = EventList()
        ev.body.addWidget(self.events, 1)
        right.addWidget(ev, 1)
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(372)
        g.addWidget(rw, 0, 1, 3, 1)
        g.setRowStretch(1, 1)
        g.setColumnStretch(0, 1)
        if self.operator_view:
            self.fault_card.hide()
        return page

    def _button(self, text, obj="", tip="", slot=None):
        b = QPushButton(text)
        if obj:
            b.setObjectName(obj)
        b.setToolTip(tip)
        b.setFocusPolicy(Qt.NoFocus)          # Space is Stop, never a click on the focused button
        if slot:
            b.clicked.connect(slot)
        return b

    def _control_card(self):
        self.state_pill = QLabel()
        self.state_pill.setFont(T.font(9, 600))
        c = Card("Run", right=self.state_pill)
        shadow(c, 18, 3, 12)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.b_run = self._button("Pause", "primary", "Run or pause the simulation", self._toggle_run)
        self.b_reset = self._button("Reset", "", "Start the run again from the home pose", self._reset)
        self.b_stop = self._button("Stop", "danger", "Zero the walking command (Space). On the gantry: pause.",
                                   self._stop)
        for b in (self.b_run, self.b_reset, self.b_stop):
            b.setMinimumHeight(34)
            row.addWidget(b, 1)
        c.body.addLayout(row)
        c.body.addWidget(muted("Test sequences (each starts with a reset)", 8.5))
        srow = QHBoxLayout()
        srow.setSpacing(5)
        self.seq_btns = {}
        for key, text in SEQ_CHIP.items():
            b = self._button(text, "chip", SEQ_SHORT[key], lambda _=False, k=key: self._sequence(k))
            b.setStyleSheet("padding: 5px 4px;")
            srow.addWidget(b, 1)
            self.seq_btns[key] = b
        c.body.addLayout(srow)
        self.seq_text = muted("No test sequence running", 8.5)
        c.body.addWidget(self.seq_text)
        self.seq_bar = Bar()
        c.body.addWidget(self.seq_bar)
        self.speed_row = QWidget()
        sl = QHBoxLayout(self.speed_row)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(muted("Simulation speed", 8.5))
        sl.addStretch(1)
        self.speed_seg = Segmented([(f"{s:g}", f"{s:g}x") for s in SPEEDS], "1", obj="chip")
        self.speed_seg.changed.connect(lambda k: self.command({"type": "speed", "value": float(k)}, f"Speed {k}x"))
        sl.addWidget(self.speed_seg)
        c.body.addWidget(self.speed_row)
        if self.operator_view:
            self.speed_row.hide()
        self.ack_label = muted("No command sent yet", 8.5)
        self.ack_label.setWordWrap(True)
        c.body.addWidget(self.ack_label)
        c.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        return c

    def _progress_card(self):
        c = Card("Run state", pad=14)
        shadow(c, 18, 3, 12)
        c.body.setSpacing(0)
        self.rows = {}
        for key, label, glyph in (("mode", "Driven by", "◉"), ("command", "Command", "➤"),
                                  ("time", "Run time" if self.operator_view else "Simulated time", "◷"),
                                  ("mass", "Robot mass", "◎")):
            r = InfoRow(label, glyph)
            c.body.addWidget(r)
            self.rows[key] = r
        self.rows["command"].setToolTip("Velocity command to the walking policy: forward vx, sideways vy (m/s)\n"
                                        "and turn rate wz (rad/s). Drive it from the web page or the keyboard there.")
        c.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        return c

    def _fault_card(self):
        right = QWidget()
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        rl.addWidget(self._button("Edit on web page", "chip", "Faults are set on the web page's Interactive tab",
                                  self.open_web))
        self.b_clear = self._button("Clear", "chip", "Remove every injected fault from this run", self._clear_faults)
        rl.addWidget(self.b_clear)
        c = Card("Injected faults", right=right, pad=14)
        c.setToolTip("Simulation only: a real robot has no fault injection. Operator view hides this card.")
        shadow(c, 18, 3, 12)
        self.fault_text = QLabel("None")
        self.fault_text.setFont(T.font(9))
        self.fault_text.setWordWrap(True)
        c.body.addWidget(self.fault_text)
        c.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        return c

    def _page_joints(self):
        page = QWidget()
        g = QVBoxLayout(page)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(10)
        g.addWidget(muted("Simulation   /   Microduck, 15 servos   /   Joints", 9))
        title = QLabel("Joints")
        title.setFont(T.font(19, 500))
        g.addWidget(title)
        card = Card("All 15 servos", right=muted("1 s: last 1 s mean; 5 s: last 5 s mean, shown once 5 s have run", 8.5))
        shadow(card, 18, 3, 12)
        self.t_joints = table(["Joint", "Servo model", "Angle (rad)", "Target (rad)", "Torque (N m)",
                               "Copper 1 s (W)", "Copper 5 s (W)", "Friction 5 s (W)", "Torque RMS 5 s (N m)",
                               "Temp. (°C)", "Steady state 5 s (°C)", "Time to limit", "Friction factor"])
        tips = {9: "Model temperature now: one thermal node per servo, assumed heat capacity and thermal resistance",
                10: "Where the temperature settles if the heat of the last 5 s goes on",
                11: "Time until the Temperature Limit(31) at the heat of the last 5 s; never if the steady state "
                    "stays under it"}
        for col, tip in tips.items():
            self.t_joints.horizontalHeaderItem(col).setToolTip(tip)
        self.t_joints.setMinimumHeight(300)
        self.t_joints.itemSelectionChanged.connect(self._joint_selected)
        card.body.addWidget(self.t_joints)
        g.addWidget(card, 3)
        charts = QHBoxLayout()
        charts.setSpacing(10)
        self.c_heat_card = Card("Copper heat, 1 s mean")
        self.c_heat = Chart("time (s)", "W")
        self.c_heat_card.body.addWidget(self.c_heat)
        self.c_temp_card = Card("Model temperature")
        self.c_temp = Chart("time (s)", "°C")
        self.c_temp_card.body.addWidget(self.c_temp)
        self.c_angle_card = Card("Angle and target")
        self.c_angle = Chart("time (s)", "rad")
        self.c_angle_card.body.addWidget(self.c_angle)
        for c in (self.c_heat_card, self.c_temp_card, self.c_angle_card):
            shadow(c, 18, 3, 12)
            charts.addWidget(c, 1)
        g.addLayout(charts, 2)
        return page

    def _page_events(self):
        page = QWidget()
        g = QVBoxLayout(page)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(10)
        g.addWidget(muted("Simulation   /   Microduck, 15 servos   /   Events", 9))
        title = QLabel("Events")
        title.setFont(T.font(19, 500))
        g.addWidget(title)
        self.ev_filter = QComboBox()
        self.ev_filter.addItems(["All", "Alarms", "Warnings", "Info"])
        self.ev_filter.currentIndexChanged.connect(lambda _: self.refresh(force=True))
        right = QWidget()
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(muted("Show", 9))
        rl.addWidget(self.ev_filter)
        rl.addWidget(self._button("Export CSV", "", "Save the events of this run as CSV", self._export_events))
        card = Card("Events of this run, newest first", right=right)
        shadow(card, 18, 3, 12)
        self.t_events = table(["Sim time (s)", "Level", "Event"])
        card.body.addWidget(self.t_events)
        g.addWidget(card, 1)
        return page

    # ------------------------------------------------------------------ actions
    def command(self, message: dict, label: str) -> int:
        ident = self.link.send(message)
        self.pending[ident] = label
        self.ack_label.setText(f"{label}: sent, waiting for the acknowledge")
        self.ack_label.setStyleSheet(f"color: {T.MUTED};")
        return ident

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.Cancel,
                                    QMessageBox.Cancel) == QMessageBox.Yes

    def _toggle_run(self):
        paused = not self.feed.paused
        self.command({"type": "pause", "value": paused}, "Pause" if paused else "Run")

    def _reset(self):
        if self.confirm("Reset the run", "Put the duck back in its home pose and start a new run?\n\n"
                        "The KPIs, charts and events of this run are cleared on every screen."):
            self.command({"type": "reset"}, "Reset")

    def _stop(self):
        self.command({"type": "stop"}, "Stop")

    def _sequence(self, key):
        if self.confirm("Start a test sequence", f"Start \"{SEQ_SHORT[key]}\"?\n\n"
                        "It resets the run first: the duck goes back to its home pose."):
            self.command({"type": "sequence", "name": key}, SEQ_SHORT[key])

    def _clear_faults(self):
        self.command({"type": "faults", "rows": []}, "Clear faults")

    def open_web(self):
        QDesktopServices.openUrl(QUrl(self.url))

    def set_view(self, key):
        for k, b in self.view_btns.items():
            b.setChecked(k == key)
        self.view.set_view(VIEWS[key], up=(1.0, 0.0, 0.0) if key == "top" else (0.0, 0.0, 1.0))

    def _joint_selected(self):
        rows = self.t_joints.selectionModel().selectedRows()
        if rows and self.feed.joints:
            self.selected = self.feed.joints[rows[0].row()]
            self.refresh(force=True)

    def _export_events(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export events", "events.csv", "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["sim_time_s", "level", "event"])
            for ev in self.feed.events:
                w.writerow([ev.get("t"), ev.get("level"), ev.get("text")])

    # ------------------------------------------------------------------ the loop
    def pump(self):
        changed = set()
        for _ in range(400):
            try:
                msg = self.link.inbox.get_nowait()
            except queue.Empty:
                break
            changed |= self.feed.apply(msg)
            if msg.get("type") == "ack":
                self._on_ack(msg)
            elif msg.get("type") == "link" and msg.get("state") == "connected":
                self._speed_forced = False
            elif msg.get("type") == "init":
                self._on_init()
        if "pose" in changed:
            self._pose_dirty = True
        now = time.perf_counter()
        if (self._pose_dirty or self.view.dirty) and now - self._last_render > 1 / 15 and self.feed.pose:
            if self._pose_dirty:
                self.view.follow(self.scene.set_pose(self.feed.pose, self.feed.bodies))
                self.view.keep_in_view()
                self._pose_dirty = False
            self._update_callouts()
            if self.pages.currentIndex() == 0 and self.view.isVisible():
                self.view.render()
            self._last_render = now
        if changed - {"pose"} and now - self._last_refresh > 0.25:
            self.refresh()

    def _on_init(self):
        if self.operator_view and not self._speed_forced:
            self._speed_forced = True
            if self.feed.speed != 1.0:
                self.command({"type": "speed", "value": 1.0}, "Real time")
        self._pose_dirty = True
        self._events_shown = None
        self.t_joints.setRowCount(len(self.feed.joints))
        for r, joint in enumerate(self.feed.joints):
            self.t_joints.setItem(r, 0, cell(pretty(joint)))
            self.t_joints.setItem(r, 1, cell(self.feed.servo.get(joint, ""), colour=T.MUTED))
            for col in range(2, 12):
                self.t_joints.setItem(r, col, cell("–", Qt.AlignRight))
            self.t_joints.setItem(r, 12, cell("–"))       # last column stretches: keep it next to its header

    def _on_ack(self, msg):
        label = self.pending.pop(msg.get("id"), msg.get("command", "command"))
        ok = msg.get("ok")
        self.ack_label.setText(f"{label}: {'accepted' if ok else 'refused, ' + msg.get('text', '')}")
        self.ack_label.setStyleSheet(f"color: {T.OK if ok else T.BAD};")

    def _update_callouts(self):
        out = []
        limit = self.feed.limit_c()
        for c in self.feed.callouts():
            sub = c["servo"] + (f"   {c['copper_w']:.2f} W, 1 s" if c["copper_w"] is not None else "")
            temp, steady = c["temp_c"], c["steady_5s_c"]
            tone = None
            if limit is not None and temp is not None and temp > limit:
                tone = "bad"
            elif limit is not None and steady is not None and steady > limit:
                tone = "warn"                           # the heat of the last 5 s would take it past the limit
            out.append({"title": pretty(c["joint"]), "sub": sub, "value": fmt(temp, 1),
                        "unit": "°C model", "anchor": c["anchor"], "tone": tone})
        self.view.callouts = out

    # ------------------------------------------------------------------ refresh (about 4 Hz)
    def refresh(self, force: bool = False):
        self._last_refresh = time.perf_counter()
        f = self.feed
        st = f.status or {}
        linked = f.link == "connected" or (f.init is not None and f.link == "connecting")
        # top bar
        if f.link == "connected":
            self.link_pill.setText(f"●  Linked   {self.url.split('//')[-1].rstrip('/')}")
            self.link_pill.setStyleSheet(f"color: {T.OK};")
        elif f.link == "disconnected":
            self.link_pill.setText("●  No link to the server")
            self.link_pill.setStyleSheet(f"color: {T.BAD};")
        else:
            self.link_pill.setText("●  Connecting")
            self.link_pill.setStyleSheet(f"color: {T.WARN};")
        label, tone = f.run_state() if f.init else ("No data", "warn")
        self.state_pill.setText(f"●  {label}")
        self.state_pill.setStyleSheet(f"color: {T.TONE[tone]};")
        # controls: valid only with a link; sequences only on the policy
        policy = st.get("mode") == "policy"
        for b in (self.b_run, self.b_reset, self.b_stop, self.b_clear):
            b.setEnabled(linked)
        self.b_run.setText("Run" if f.paused else "Pause")
        for b in self.seq_btns.values():
            b.setEnabled(linked and policy)
            b.setToolTip("" if policy else "Test sequences drive the walking policy; this run is on the gantry")
        self.speed_seg.set(f"{f.speed:g}")
        # header chip
        t = st.get("t")
        if t is None:
            self.chip_time.setText("–")
        elif self.operator_view and f.speed == 1.0:
            self.chip_time.setText(f"Run time  {t:.1f} s")
        else:
            speed_note = "" if f.speed == 1.0 else f"   ·   speed {f.speed:g}x"
            self.chip_time.setText(f"Simulated  {t:.1f} s{speed_note}   ·   runs at {f.rt * f.speed:.2f}x real time")
        # sequence progress and run state
        seq = st.get("sequence")
        if seq:
            total = next((s["length_s"] for s in (f.init or {}).get("sequences", []) if s["id"] == seq["name"]), None)
            frac = 1 - seq["left_s"] / total if total else 0.0
            done = seq["left_s"] <= 0
            self.seq_text.setText(f"{seq['label']}: " + ("done" if done else
                                                         f"{100 * frac:.0f} %, {seq['left_s']:.1f} s left"))
            self.seq_bar.set(frac)
        else:
            self.seq_text.setText("No test sequence running")
            self.seq_bar.set(0.0)
        self.rows["mode"].set(MODE_TEXT.get(st.get("mode"), "–"))
        cmd = st.get("command")
        self.rows["command"].set("–" if cmd is None else
                                 f"{cmd[0]:+.2f}, {cmd[1]:+.2f} m/s, {cmd[2]:+.2f} rad/s")
        self.rows["time"].set("–" if t is None else f"{t:.1f} s")
        mass = st.get("total_mass_kg")
        extra = st.get("extra_mass_kg") or 0.0
        self.rows["mass"].set("–" if mass is None else f"{mass:.3f} kg" + (f" (+{extra:.3f})" if extra else ""),
                              "warn" if extra else None)
        # faults
        if not self.operator_view:
            lines = []
            for row in f.faults:
                what = (f"{pretty(row['joint'])} friction x{row['value']:g}" if row["kind"] == "friction"
                        else f"{row['value']:g} kg on the trunk")
                span = f"from {row['start']:g} s" + (f" for {row['duration']:g} s" if row.get("duration") else
                                                       " to the end")
                lines.append(f"• {what}, {span}")
            acting = list((st.get("friction_scale") or {}).keys())
            if acting:
                lines.append(f"Acting now: friction on {', '.join(pretty(j) for j in acting)}")
            self.fault_text.setText("\n".join(lines) or "None")
        # KPIs
        k = f.kpis()
        self.k_heat.set(fmt(k["leg_copper_w"], 2))
        self.k_speed.set(fmt(k["speed"], 3), None if cmd is None else f"5 s mean, command {cmd[0]:+.2f}")
        self.k_turn.set(fmt(k["yaw_rate"], 2), None if cmd is None else f"5 s mean, command {cmd[2]:+.2f}")
        tilt = k["max_tilt_deg"]
        self.k_tilt.set(fmt(tilt, 1), None, (tilt or 0) / 90, FALL_TILT_DEG / 90,
                        "bad" if tilt is not None and tilt >= FALL_TILT_DEG else None)
        share = (f.last_row or {}).get("off_feet")
        pct = None if share is None else 100 * share
        self.k_feet.set(fmt(pct, 1), None, (pct or 0) / 20, OFF_FEET_LIMIT / 20,
                        "bad" if pct is not None and pct > OFF_FEET_LIMIT else None)
        self.k_ratio.set(fmt(k["knee_ratio"], 2))
        hot_joint, hot = f.hottest()
        limit = f.limit_c()
        self.k_temp.set(fmt(hot, 1), "model" if hot_joint is None else f"model, {pretty(hot_joint).lower()}",
                        (hot or 0) / 100, None if limit is None else limit / 100,
                        "bad" if hot is not None and limit is not None and hot > limit else None)
        self.events.set_items(f.events)
        # status bar
        meta = (f.init or {}).get("meta", {})
        pol = meta.get("policy") or {}
        pol_text = pol.get("file", pol) if isinstance(pol, dict) else pol
        self.status_text.setText(
            "Simulation, not the real robot. Temperature: one thermal node per servo, C and R_th assumed."
            f"   |   MuJoCo {meta.get('mujoco', '–')}, BAM {meta.get('bam_model', '–')}, policy {pol_text or '–'},"
            f" microduck_rl {str(meta.get('microduck_rl_commit', '–'))[:7]}   |   server {self.server_note}")
        page = self.pages.currentIndex()
        if page == 1 or force:
            self._refresh_joints()
        if page == 2 or force:
            self._refresh_events()

    def _refresh_joints(self):
        rows = self.feed.joint_table()
        t = self.t_joints
        if t.rowCount() != len(rows):
            return
        ready, limit = self.feed.ready(), self.feed.limit_c()
        for r, row in enumerate(rows):
            temp, steady = row["temp_c"], row["steady_5s_c"]
            vals = (fmt(row["angle_rad"], 3), fmt(row["target_rad"], 3), fmt(row["torque_nm"], 3),
                    fmt(row["copper_1s_w"], 3), fmt(row["copper_5s_w"], 3), fmt(row["friction_5s_w"], 3),
                    fmt(row["torque_rms_5s_nm"], 3), fmt(temp, 1), fmt(steady, 1),
                    duration_text(row["time_to_limit_s"], ready), f"x{row['friction_scale']:g}")
            tones = {
                9: T.BAD if temp is not None and limit is not None and temp > limit else T.INK,
                10: T.WARN if steady is not None and limit is not None and steady > limit else T.INK,
                11: T.WARN if row["time_to_limit_s"] is not None else T.INK,
                12: T.WARN if row["friction_scale"] != 1.0 else T.INK,
            }
            for c, v in enumerate(vals, start=2):
                it = t.item(r, c)
                if it is not None and it.text() != v:
                    it.setText(v)
                    if c in tones:
                        it.setForeground(QColor(tones[c]))
        j = self.selected
        heat = self.feed.series("cu1_" + j)
        self.c_heat_card.title.setText(f"Copper heat, 1 s mean: {pretty(j)}")
        self.c_heat.set([(pretty(j), T.ACCENT, heat)])
        self.c_temp_card.title.setText(f"Model temperature: {pretty(j)}")
        self.c_temp.set([(pretty(j), T.ACCENT, self.feed.series("T_" + j))])
        self.c_angle_card.title.setText(f"Angle and target: {pretty(j)}")
        self.c_angle.set([("angle", T.ACCENT, self.feed.series("q_" + j)),
                          ("target, before the servo delay", T.INFO, self.feed.series("qt_" + j))])

    def _refresh_events(self):
        want = {0: None, 1: "alarm", 2: "warn", 3: "info"}[self.ev_filter.currentIndex()]
        rows = [e for e in self.feed.events if want is None or e.get("level") == want]
        key = (len(self.feed.events), want, id(self.feed.init))
        if key == self._events_shown:
            return
        self._events_shown = key
        t = self.t_events
        t.setUpdatesEnabled(False)
        t.setRowCount(len(rows))
        tone = {"alarm": T.BAD, "warn": T.WARN, "info": T.INFO, "ok": T.OK}
        for r, ev in enumerate(reversed(rows)):
            t.setItem(r, 0, cell(f"{ev.get('t', 0):.2f}", Qt.AlignRight, T.MUTED))
            t.setItem(r, 1, cell(ev.get("level", ""), colour=tone.get(ev.get("level"))))
            t.setItem(r, 2, cell(ev.get("text", "")))
        t.setUpdatesEnabled(True)

    def closeEvent(self, e):
        self.timer.stop()
        self.plotter.close()
        super().closeEvent(e)


def log_fit(w: Console) -> list[str]:
    """Log, per page, whether it fits the window without scrolling (on the real screen and scaling)."""
    screen = QApplication.primaryScreen()
    geo = screen.availableGeometry()
    out = [f"screen {geo.width()} x {geo.height()} logical px, scale {screen.devicePixelRatio():g}"]
    have = w.pages.currentWidget().viewport().size()      # hidden pages are not laid out: use the shown one
    for i, name in enumerate(("Overview", "Joints", "Events")):
        need = w.pages.widget(i).widget().minimumSizeHint()
        fits = need.width() <= have.width() and need.height() <= have.height()
        out.append(f"{name}: needs {need.width()} x {need.height()}, has {have.width()} x {have.height()}"
                   f" -> {'fits' if fits else 'SCROLLS'}")
    for line in out:
        log.info(line)
    return out


def _logging():
    fmt_ = "%(asctime)s %(name)s %(levelname)s %(message)s"
    if sys.stderr is None:                     # started with pythonw (the launcher): no console, log to a file
        folder = Path.cwd() / "runs"
        folder.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, format=fmt_, filename=folder / "console.log", encoding="utf-8")
    else:
        logging.basicConfig(level=logging.INFO, format=fmt_)
    for noisy in ("tornado.access", "websockets"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class Recorder:
    """Frames of the whole window for a video: ``frame_00000.png``, ... in ``out_dir``.

    ``grab_frame`` refreshes the window and its 3D view, saves one frame and says whether
    more are wanted; ``start`` calls it from a timer at ``fps`` and then calls ``on_done``.
    Grabbing renders the widgets themselves, so it works with the screen locked or offscreen.
    """

    def __init__(self, window, out_dir, fps: float = 15.0, seconds: float = 10.0):
        self.window, self.out = window, Path(out_dir)
        self.frames = max(1, round(fps * seconds))
        self.interval_ms = max(1, round(1000.0 / fps))
        self.count = 0
        self.out.mkdir(parents=True, exist_ok=True)
        self._timer = None

    def grab_frame(self) -> bool:
        w = self.window
        w.pump()
        w.refresh(force=True)
        w.view.render()
        w.grab().save(str(self.out / f"frame_{self.count:05d}.png"))
        self.count += 1
        return self.count < self.frames

    def start(self, on_done=lambda: None):
        self._timer = QTimer()
        self._timer.setInterval(self.interval_ms)

        def tick():
            if not self.grab_frame():
                self._timer.stop()
                log.info("recorded %d frames to %s", self.count, self.out)
                on_done()

        self._timer.timeout.connect(tick)
        self._timer.start()


def main(args) -> int:
    """``joint-health console``: join the live server on the port, or start it, then open the window."""
    from ..live import server
    from .link import Link

    _logging()
    QLocale.setDefault(QLocale.c())                    # decimal point, not the system's comma
    if sys.platform == "win32":                         # own taskbar group and icon, not python.exe's
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(T.QSS)
    app.setFont(T.font(9.5))
    app.setWindowIcon(QIcon(logo_pixmap(64)))
    port = args.port
    running = None
    if server.ours_on(port):
        note = f"localhost:{port}, shared with the server already running"
    else:
        from ..live.session import LiveSession

        try:
            running = server.serve_in_thread(LiveSession(), port=port)
        except (OSError, FileNotFoundError) as error:
            log.exception("could not start the live server")
            QMessageBox.critical(None, APP_NAME, f"Could not start the live simulation on port {port}:\n\n{error}")
            return 1
        note = f"localhost:{port}, started by this console"
    log.info("console on %s (%s)", port, note)
    link = Link(f"ws://127.0.0.1:{port}/ws")
    w = Console(link, url=f"http://localhost:{port}/", operator_view=args.operator_view, server_note=note)
    if getattr(args, "sequence", None):
        QTimer.singleShot(1500, lambda: w.command({"type": "sequence", "name": args.sequence},
                                                  SEQ_SHORT[args.sequence]))
    if getattr(args, "page", None):
        w.go({"overview": 0, "joints": 1, "events": 2}[args.page])
    w.showMaximized()
    size = getattr(args, "record_size", None) or ("1920x1080" if getattr(args, "record", None) else None)
    if size:
        # a fixed size, so frames match from machine to machine (offscreen has no real screen)
        width, height = (int(v) for v in size.lower().split("x"))
        w.showNormal()
        w.resize(width, height)
    QTimer.singleShot(2500, lambda: log_fit(w))
    if args.screenshot:
        shot = Path(args.screenshot)
        delay = int(1000 * getattr(args, "screenshot_after", 6.0))
        QTimer.singleShot(delay, lambda: (w.refresh(force=True), w.view.render(), w.grab().save(str(shot)),
                                          app.quit()))
    if getattr(args, "record", None):
        w.recorder = Recorder(w, args.record, fps=args.record_fps, seconds=args.record_seconds)
        delay = int(1000 * getattr(args, "screenshot_after", 6.0))
        QTimer.singleShot(delay, lambda: w.recorder.start(on_done=app.quit))
    try:
        return app.exec()
    finally:
        link.stop()
        if running is not None:
            running.stop()
