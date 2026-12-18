"""Painted widgets of the console: cards, KPI tiles, events, charts, and the 3D view with callouts."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import theme as T


def shadow(w: QWidget, blur=28, dy=6, alpha=22):
    e = QGraphicsDropShadowEffect(w)
    e.setBlurRadius(blur)
    e.setOffset(0, dy)
    e.setColor(T.qc("#5a4a3a", alpha))
    w.setGraphicsEffect(e)


class Card(QFrame):
    """White rounded card with a title row; add content to .body (a QVBoxLayout)."""

    def __init__(self, title: str = "", right: QWidget | None = None, pad=16):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(pad, pad - 2, pad, pad)
        lay.setSpacing(8)
        if title or right:
            row = QHBoxLayout()
            row.setSpacing(8)
            self.title = QLabel(title)
            self.title.setObjectName("cardTitle")
            row.addWidget(self.title)
            row.addStretch(1)
            if right is not None:
                row.addWidget(right)
            lay.addLayout(row)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        lay.addLayout(self.body, 1)


def muted(text: str, size=9.0) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setFont(T.font(size))
    return lab


class Bar(QWidget):
    """Bar with a limit marker: the fill turns red past the limit."""

    def __init__(self):
        super().__init__()
        self.frac, self.mark, self.bad = 0.0, None, False
        self.setFixedHeight(10)

    def set(self, frac, mark=None, bad=False):
        self.frac, self.mark, self.bad = max(0.0, min(1.0, frac)), mark, bad
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 2, self.width(), 6)
        p.setPen(Qt.NoPen)
        p.setBrush(T.qc("#efebe6"))
        p.drawRoundedRect(r, 3, 3)
        w = r.width() * self.frac
        if w > 0:
            p.setBrush(T.qc(T.BAD if self.bad else T.ACCENT))
            p.drawRoundedRect(QRectF(0, 2, max(6, w), 6), 3, 3)
        if self.mark is not None:
            x = r.width() * max(0.0, min(1.0, self.mark))
            p.setBrush(T.qc(T.INK))
            p.drawRoundedRect(QRectF(x - 1.5, 0, 3, 10), 1.5, 1.5)


class KpiCard(Card):
    """Title, big value with unit, a context line, and a bar when the value has a limit."""

    def __init__(self, title, unit, note="", bar=False):
        super().__init__(title, pad=13)
        self.body.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.value = QLabel("–")
        self.value.setFont(T.font(20, 500))
        self.unit = muted(unit, 10)
        row.addWidget(self.value)
        row.addWidget(self.unit, 0, Qt.AlignBottom)
        row.addStretch(1)
        self.body.addLayout(row)
        self.note = muted(note, 8.5)
        self.note.setWordWrap(True)
        self.body.addWidget(self.note)
        self.bar = Bar() if bar else None
        if self.bar is not None:
            self.body.addWidget(self.bar)
        self.body.addStretch(1)

    def set(self, value: str, note: str | None = None, frac=0.0, mark=None, tone: str | None = None):
        self.value.setText(value)
        self.value.setStyleSheet(f"color: {T.TONE[tone]};" if tone in ("warn", "bad") else "")
        if note is not None:
            self.note.setText(note)
        if self.bar is not None:
            self.bar.set(frac, mark, tone == "bad")


class InfoRow(QWidget):
    def __init__(self, label: str, glyph: str = "•"):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        g = QLabel(glyph)
        g.setFixedWidth(18)
        g.setStyleSheet(f"color: {T.MUTED};")
        self.label = QLabel(label)
        self.label.setFont(T.font(9.5))
        self.value = QLabel("–")
        self.value.setFont(T.font(9.5, 600))
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(g)
        lay.addWidget(self.label)
        lay.addStretch(1)
        lay.addWidget(self.value)

    def set(self, v: str, tone: str | None = None):
        self.value.setText(v)
        self.value.setStyleSheet(f"color: {T.TONE[tone]};" if tone else "")


class EventList(QWidget):
    """Events as small tinted cards, newest first."""

    COLS = {"alarm": (T.BAD, "#fdf0ee"), "warn": (T.WARN, "#fdf6e6"), "ok": (T.OK, "#eef8f1"),
            "info": (T.INFO, "#eef4fb")}

    def __init__(self):
        super().__init__()
        self.items: list[dict] = []
        self.setMinimumHeight(60)

    def set_items(self, events):
        self.items = list(events)[::-1][:40]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y, w, hh = 0.0, self.width(), 50
        if not self.items:
            p.setPen(T.qc(T.MUTED))
            p.setFont(T.font(9))
            p.drawText(QRectF(0, 0, w, 40), Qt.AlignLeft | Qt.AlignVCenter, "No events yet.")
        for ev in self.items:
            if y + hh > self.height():
                break
            fg, bg = self.COLS.get(ev.get("level"), self.COLS["info"])
            r = QRectF(0, y, w, hh - 7)
            p.setPen(Qt.NoPen)
            p.setBrush(T.qc(bg))
            p.drawRoundedRect(r, 9, 9)
            p.setBrush(T.qc(fg))
            p.drawRoundedRect(QRectF(10, y + 10, 8, 8), 2, 2)
            text = ev.get("text", "")
            head, _, tail = text.partition(": ")
            if not tail:                         # no "subject: detail" form: first word as the title
                head, _, tail = text.partition(" ")
                head = head.capitalize()
            p.setPen(T.qc(T.INK))
            p.setFont(T.font(9.5, 600))
            fm = p.fontMetrics()
            p.drawText(QRectF(26, y + 5, w - 96, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(head, Qt.ElideRight, int(w - 96)))
            p.setPen(T.qc(T.MUTED))
            p.setFont(T.font(8.5))
            fm = p.fontMetrics()
            p.drawText(QRectF(26, y + 22, w - 34, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(tail, Qt.ElideRight, int(w - 34)))
            p.drawText(QRectF(w - 80, y + 5, 70, 18), Qt.AlignRight | Qt.AlignVCenter, f"t {ev.get('t', 0):.1f} s")
            y += hh


class Chart(QWidget):
    """Clean line chart: series = [(label, colour, [(x, y)])], hlines = [(y, colour)]."""

    def __init__(self, xlabel="", ylabel=""):
        super().__init__()
        self.xlabel, self.ylabel = xlabel, ylabel
        self.series, self.hlines = [], []
        self.xr = self.yr = None
        self.setMinimumHeight(160)

    def set(self, series, hlines=(), xr=None, yr=None):
        self.series, self.hlines, self.xr, self.yr = series, list(hlines), xr, yr
        self.update()

    @staticmethod
    def _ticks(lo, hi, n=5):
        span = hi - lo or 1
        raw = span / n
        p = 10 ** math.floor(math.log10(raw))
        step = next((k * p for k in (1, 2, 2.5, 5, 10) if span / (k * p) <= n), 10 * p)
        v = math.ceil(lo / step) * step
        out = []
        while v <= hi + 1e-9:
            out.append(round(v, 10))
            v += step
        return out, step

    @staticmethod
    def _decimals(step) -> int:
        """Digits that show every tick of this step exactly (a 2.5 step needs one)."""
        d = max(0, -math.floor(math.log10(step) + 1e-9))
        while d < 6 and abs(step * 10 ** d - round(step * 10 ** d)) > 1e-6:
            d += 1
        return d

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        L, R, Tp, B = 54, 12, 26, 30
        pts = [q for s in self.series for q in s[2]]
        xr = self.xr or ((min(q[0] for q in pts), max(q[0] for q in pts)) if pts else (0, 1))
        if self.yr:
            yr = self.yr
        elif pts:
            lo, hi = min(q[1] for q in pts), max(q[1] for q in pts)
            pad = 0.08 * (hi - lo or abs(hi) or 1)
            yr = (lo - pad, hi + pad)
        else:
            yr = (0, 1)
        if xr[1] - xr[0] < 1e-12:
            xr = (xr[0] - 1, xr[1] + 1)
        if yr[1] - yr[0] < 1e-12:
            yr = (yr[0] - 1, yr[1] + 1)
        X = lambda v: L + (v - xr[0]) / (xr[1] - xr[0]) * (w - L - R)    # noqa: E731
        Y = lambda v: h - B - (v - yr[0]) / (yr[1] - yr[0]) * (h - B - Tp)  # noqa: E731
        p.setFont(T.font(8))
        yt, ys = self._ticks(*yr, n=max(2, min(6, int((h - B - Tp) / 26))))
        for v in yt:
            p.setPen(QPen(T.qc("#efebe6"), 1))
            p.drawLine(QPointF(L, Y(v)), QPointF(w - R, Y(v)))
            p.setPen(T.qc(T.MUTED))
            p.drawText(QRectF(0, Y(v) - 8, L - 8, 16), Qt.AlignRight | Qt.AlignVCenter,
                       f"{v:.{min(self._decimals(ys), 3)}f}")
        xt, xs = self._ticks(*xr, n=6)
        for v in xt:
            p.drawText(QRectF(X(v) - 30, h - B + 4, 60, 14), Qt.AlignCenter, f"{v:.{min(self._decimals(xs), 2)}f}")
        p.drawText(QRectF(L, h - 14, w - L - R, 14), Qt.AlignCenter, self.xlabel)
        p.drawText(QRectF(L, 2, w - L - R, 16), Qt.AlignLeft | Qt.AlignVCenter, self.ylabel)
        if not pts:
            p.drawText(QRectF(L, Tp, w - L - R, h - B - Tp), Qt.AlignCenter, "no data yet")
        p.setClipRect(QRectF(L, Tp - 4, w - L - R, h - B - Tp + 8))
        for v, col in self.hlines:
            p.setPen(QPen(T.qc(col), 1.2, Qt.DashLine))
            p.drawLine(QPointF(L, Y(v)), QPointF(w - R, Y(v)))
        for _lab, col, data in self.series:
            if len(data) > 1:
                path = QPainterPath(QPointF(X(data[0][0]), Y(data[0][1])))
                for x, y in data[1:]:
                    path.lineTo(X(x), Y(y))
                p.setPen(QPen(T.qc(col), 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
        p.setClipping(False)
        x = w - R
        p.setFont(T.font(8.5))
        for lab, col, _d in reversed(self.series):
            tw = p.fontMetrics().horizontalAdvance(lab)
            x -= tw + 6
            p.setPen(T.qc(T.MUTED))
            p.drawText(QPointF(x, 14), lab)
            x -= 14
            p.setPen(Qt.NoPen)
            p.setBrush(T.qc(col))
            p.drawEllipse(QPointF(x + 5, 10), 4, 4)
            x -= 10


class Segmented(QWidget):
    """Row of exclusive buttons. changed(str) fires on a click."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str, obj="seg"):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.btn = {}
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName(obj)
            b.setCheckable(True)
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: self._click(k))
            lay.addWidget(b)
            self.btn[key] = b

    def _click(self, k):
        self.set(k)
        self.changed.emit(k)

    def set(self, k):
        for key, b in self.btn.items():
            b.setChecked(key == k)


class View3D(QWidget):
    """Offscreen VTK render shown as an image, with callout cards painted beside the robot.

    Drag to orbit (turntable, z up), wheel to zoom. The robot's screen rectangle comes from projecting
    its own mesh points (``subject_points``), so the floor grid behind it does not count as robot.
    """

    viewChanged = Signal()

    def __init__(self, plotter, subject_points):
        super().__init__()
        self.pl = plotter
        self.subject_points = subject_points      # callable -> (n, 3) world points of the robot
        self.img: QImage | None = None
        self.callouts: list[dict] = []           # {title, sub, value, unit, anchor (x, y, z), tone}
        self._drag = None
        self._turned = False
        self.dirty = True
        self.need_fit = True
        self.card_rects: list[QRectF] = []
        self.cw, self.ch = 178, 78               # callout card size
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(520, 300)
        self.setCursor(Qt.OpenHandCursor)

    # ---- projection ---------------------------------------------------------------------------
    def _matrix(self) -> np.ndarray:
        import pyvista as pv

        w, h = max(1, self.width()), max(1, self.height())
        m = self.pl.camera.GetCompositeProjectionTransformMatrix(w / h, -1, 1)
        return pv.array_from_vtkmatrix(m)

    def project_many(self, xyz) -> np.ndarray:
        """(n, 3) world points -> (n, 2) logical px in this widget."""
        pts = np.asarray(xyz, float).reshape(-1, 3)
        hom = np.c_[pts, np.ones(len(pts))] @ self._matrix().T
        ndc = hom[:, :3] / hom[:, 3:4]
        return np.c_[(ndc[:, 0] + 1) / 2 * self.width(), (1 - ndc[:, 1]) / 2 * self.height()]

    def project(self, xyz) -> QPointF:
        x, y = self.project_many(xyz)[0]
        return QPointF(float(x), float(y))

    def robot_rect(self) -> QRectF:
        s = self.project_many(self.subject_points())
        lo, hi = s.min(axis=0), s.max(axis=0)
        return QRectF(lo[0], lo[1], hi[0] - lo[0], hi[1] - lo[1])

    # ---- camera -------------------------------------------------------------------------------
    def _pan(self, dx, dy):
        """Move the camera sideways so the image shifts by (-dx, -dy) logical px; the orbit centre moves with it."""
        cam = self.pl.camera
        pos, foc, up = (np.array(v, float) for v in (cam.position, cam.focal_point, cam.up))
        d = np.linalg.norm(foc - pos)
        per_px = 2 * d * math.tan(math.radians(cam.view_angle) / 2) / max(1, self.height())
        fwd = (foc - pos) / d
        rt = np.cross(fwd, up)
        rt /= np.linalg.norm(rt)
        shift = (rt * dx - np.cross(rt, fwd) * dy) * per_px
        cam.position, cam.focal_point = tuple(pos + shift), tuple(foc + shift)

    def fit(self):
        """Centre the robot and zoom until it fills the height, with both side gutters free for the cards."""
        self.need_fit = False
        w, h = self.width(), self.height()
        free_w = w - 2 * (self.cw + 44)
        for _ in range(8):
            r = self.robot_rect()
            if r.width() <= 0 or r.height() <= 0:
                return
            k = max(0.5, min(2.5, min(free_w / r.width(), (h - 40) / r.height())))
            dx, dy = r.center().x() - w / 2, r.center().y() - h / 2
            if abs(k - 1) < 0.01 and abs(dx) < 2 and abs(dy) < 2:
                break
            self._pan(dx, dy)
            self.pl.camera.Zoom(k)
        self.pl.renderer.ResetCameraClippingRange()

    def keep_in_view(self):
        """Fit again when the robot leaves its free area (it turned, squatted or fell) and nobody is dragging."""
        if self._drag is not None or self.width() < 400:
            return
        r = self.robot_rect()
        if (r.top() < 6 or r.bottom() > self.height() - 6 or r.left() < self.cw + 30
                or r.right() > self.width() - self.cw - 30):
            self.need_fit = True
            self.dirty = True

    def follow(self, dxy):
        """Move the camera with the robot (x, y in m), so a walking duck stays in the view."""
        if not np.any(dxy):
            return
        cam = self.pl.camera
        shift = np.array([dxy[0], dxy[1], 0.0])
        cam.position = tuple(np.array(cam.position) + shift)
        cam.focal_point = tuple(np.array(cam.focal_point) + shift)
        self.dirty = True

    EL_MIN, EL_MAX = math.radians(2.0), math.radians(89.0)

    def orbit(self, d_az, d_el):
        """Turntable about the vertical through the focal point, tilt within EL_MIN..EL_MAX, z kept up (rad)."""
        cam = self.pl.camera
        foc, pos, up = (np.array(v, float) for v in (cam.focal_point, cam.position, cam.up))
        v = pos - foc
        r = float(np.linalg.norm(v))
        az = math.atan2(v[1], v[0]) if math.hypot(v[0], v[1]) > 1e-3 * r else math.atan2(-up[1], -up[0])
        az += d_az
        el = min(self.EL_MAX, max(self.EL_MIN, math.asin(max(-1.0, min(1.0, v[2] / r))) + d_el))
        cam.position = tuple(foc + r * np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az),
                                                 math.sin(el)]))
        cam.up = (0.0, 0.0, 1.0)
        self.pl.renderer.ResetCameraClippingRange()
        self.dirty = True

    def set_view(self, direction, up=(0.0, 0.0, 1.0)):
        """Look at the robot from ``direction`` (a vector from the robot to the camera), then fit."""
        cam = self.pl.camera
        foc = np.array(cam.focal_point, float)
        d = np.linalg.norm(np.array(cam.position, float) - foc)
        v = np.asarray(direction, float)
        cam.position = tuple(foc + d * v / np.linalg.norm(v))
        cam.up = tuple(up)
        self.need_fit = True
        self.dirty = True

    # ---- render and paint ---------------------------------------------------------------------
    def render(self):
        w, h = max(64, self.width()), max(64, self.height())
        dpr = self.devicePixelRatioF()
        W, H = int(w * dpr), int(h * dpr)
        if tuple(self.pl.window_size) != (W, H):
            self.pl.window_size = (W, H)
            self.need_fit = True
        if self.need_fit and self.width() >= 400 and self.height() >= 200:
            self.fit()
        self.pl.render()
        a = np.ascontiguousarray(self.pl.screenshot(return_img=True))
        self.img = QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format_RGB888).copy()
        self.img.setDevicePixelRatio(dpr)
        self.dirty = False
        self.update()

    def showEvent(self, e):
        self.need_fit = True
        self.dirty = True
        super().showEvent(e)

    def resizeEvent(self, e):
        self.dirty = True
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        self._drag = e.position()
        self._turned = False
        self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, e):
        self._drag = None
        if self._turned:
            self._turned = False
            self.need_fit = True
            self.dirty = True
        self.setCursor(Qt.OpenHandCursor)
        self.update()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        d = e.position() - self._drag
        self._drag = e.position()
        self._turned = True
        self.orbit(-math.radians(d.x() * 0.35), math.radians(d.y() * 0.25))
        self.viewChanged.emit()

    def wheelEvent(self, e):
        self.pl.camera.Zoom(1.0 + e.angleDelta().y() / 1200.0)
        r = self.robot_rect()
        if r.left() < self.cw + 30 or r.right() > self.width() - self.cw - 30:
            self.need_fit = True                 # never let the robot grow under the cards
        self.dirty = True

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(path)
        if self.img is not None:
            p.drawImage(0, 0, self.img)
        p.setClipping(False)
        self.card_rects = []
        if self._turned or self.img is None or not self.callouts:
            return                               # no card while turning, so no text ever lies over the robot
        # half the cards on each side: the ones whose point is further left go left, so leaders do not cross
        order = sorted(self.callouts, key=lambda c: self.project(c["anchor"]).x())
        for i, c in enumerate(order):
            c["side_now"] = "l" if i < (len(order) + 1) // 2 else "r"
        for side in ("l", "r"):
            cs = sorted([c for c in self.callouts if c["side_now"] == side],
                        key=lambda c: self.project(c["anchor"]).y())
            x = 14 if side == "l" else self.width() - self.cw - 14
            ys, last = [], 2
            for c in cs:
                y = self.project(c["anchor"]).y() - self.ch / 2
                y = max(14, last + 12, min(y, self.height() - self.ch - 14))
                ys.append(y)
                last = y + self.ch
            over = last - (self.height() - 14)
            if over > 0:
                ys = [y - over for y in ys]
            for c, y in zip(cs, ys):
                self._callout(p, c, x, y)

    def _callout(self, p: QPainter, c, x, y):
        a = self.project(c["anchor"])
        cw, ch = self.cw, self.ch
        r = QRectF(x, y, cw, ch)
        self.card_rects.append(r)
        joint = QPointF(r.right() if c["side_now"] == "l" else r.left(), r.center().y())
        knee = QPointF(joint.x() + (16 if c["side_now"] == "l" else -16), joint.y())
        p.setPen(QPen(T.qc("#9a948c", 200), 1.2))
        p.drawPolyline([joint, knee, a])
        p.setPen(QPen(T.qc(T.ACCENT), 2.0))
        p.setBrush(T.qc("#ffffff"))
        p.drawEllipse(a, 6.0, 6.0)
        p.setPen(Qt.NoPen)
        p.setBrush(T.qc(T.ACCENT))
        p.drawEllipse(a, 3.0, 3.0)
        for k in range(4, 0, -1):
            p.setBrush(T.qc("#5a4a3a", 6))
            p.drawRoundedRect(r.adjusted(-k, -k + 3, k, k + 3), 12, 12)
        p.setBrush(T.qc("#ffffff", 246))
        p.setPen(QPen(T.qc(T.LINE), 1))
        p.drawRoundedRect(r, 11, 11)
        p.setPen(T.qc(T.INK))
        p.setFont(T.font(9, 600))
        p.drawText(QRectF(x + 12, y + 8, cw - 24, 16), Qt.AlignLeft | Qt.AlignVCenter, c["title"])
        p.setPen(T.qc(T.MUTED))
        p.setFont(T.font(7.5))
        p.drawText(QRectF(x + 12, y + 23, cw - 24, 14), Qt.AlignLeft | Qt.AlignVCenter, c.get("sub", ""))
        p.setPen(T.qc(T.TONE[c["tone"]]) if c.get("tone") in ("warn", "bad") else T.qc(T.INK))
        p.setFont(T.font(17, 500))
        fm = p.fontMetrics()
        p.drawText(QPointF(x + 12, y + ch - 13), c["value"])
        p.setPen(T.qc(T.MUTED))
        p.setFont(T.font(8.5))
        p.drawText(QPointF(x + 16 + fm.horizontalAdvance(c["value"]), y + ch - 13), c.get("unit", ""))
