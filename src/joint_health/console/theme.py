"""Console theme: warm grey surface, white cards, one orange accent, Helvetica (Arial on Windows).

Green, amber and red carry state only (ok, warning, alarm); no other colour carries meaning.
"""

from PySide6.QtGui import QColor, QFont

BG = "#efece8"
CARD = "#ffffff"
CARD_WARM = "#fbf9f6"
LINE = "#e6e1da"
INK = "#1d1d1f"
MUTED = "#8a847c"
ACCENT = "#f26a1b"
ACCENT_SOFT = "#fde7d9"
OK = "#2e9e5b"
WARN = "#e0a320"
BAD = "#d64534"
INFO = "#3b82c4"
FAMILY = "Helvetica"
TONE = {"ok": OK, "warn": WARN, "bad": BAD, "info": INFO, "muted": MUTED}


def font(size: float, weight: int = 400) -> QFont:
    f = QFont(FAMILY)
    f.setStyleHint(QFont.SansSerif)
    f.setPointSizeF(size)
    f.setWeight(QFont.Weight(weight))
    return f


def qc(hexstr: str, alpha: int = 255) -> QColor:
    c = QColor(hexstr)
    c.setAlpha(alpha)
    return c


QSS = f"""
* {{ font-family: Helvetica, Arial, sans-serif; color: {INK}; }}
QMainWindow, #root {{ background: {BG}; }}
QToolTip {{ background: {INK}; color: white; border: none; padding: 5px 8px; border-radius: 6px; }}
#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; }}
#cardTitle {{ font-size: 10.5pt; font-weight: 600; }}
#muted {{ color: {MUTED}; }}
#topbar {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 16px; }}
#brand {{ font-size: 13pt; font-weight: 700; }}
QPushButton#nav {{ background: transparent; border: 1px solid transparent; padding: 7px 14px; border-radius: 10px;
  font-size: 10pt; color: {INK}; }}
QPushButton#nav:hover {{ background: #f4f1ed; }}
QPushButton#nav:checked {{ background: #f1ede8; font-weight: 600; border: 1px solid {LINE}; }}
QPushButton {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px 12px; font-size: 9.5pt; }}
QPushButton:hover {{ border-color: #cfc7bd; background: #faf8f5; }}
QPushButton:disabled {{ color: #b9b3ab; background: #f6f4f1; border-color: #eeeae5; }}
QPushButton#primary {{ background: {ACCENT}; color: white; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#primary:hover {{ background: #e45f12; }}
QPushButton#primary:disabled {{ background: #f6c4a5; border-color: #f6c4a5; color: white; }}
QPushButton#danger {{ color: {BAD}; border-color: #f1c9c3; font-weight: 600; }}
QPushButton#danger:hover {{ background: #fdf1ef; }}
QPushButton#seg {{ border-radius: 9px; padding: 6px 10px; }}
QPushButton#seg:checked {{ background: {INK}; color: white; border-color: {INK}; font-weight: 600; }}
QPushButton#chip {{ border-radius: 9px; padding: 5px 10px; font-size: 9pt; }}
QPushButton#chip:checked {{ background: {INK}; color: white; border-color: {INK}; }}
QPushButton#pill {{ border-radius: 12px; padding: 4px 12px; font-size: 9pt; }}
QComboBox {{ background: {CARD_WARM}; border: 1px solid {LINE}; border-radius: 9px; padding: 5px 9px; font-size: 9.5pt; }}
QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid {LINE}; selection-background-color: {ACCENT_SOFT};
  selection-color: {INK}; outline: none; }}
QTableWidget {{ background: white; border: none; gridline-color: transparent; font-size: 9.5pt;
  selection-background-color: {ACCENT_SOFT}; selection-color: {INK}; alternate-background-color: #faf8f6; }}
QTableWidget::item {{ padding: 4px 6px; border-bottom: 1px solid #f1ede8; }}
QHeaderView::section {{ background: white; border: none; border-bottom: 1px solid {LINE}; padding: 6px 6px;
  color: {MUTED}; font-size: 9pt; font-weight: 600; }}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #d9d3cb; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #d9d3cb; border-radius: 4px; min-width: 30px; }}
QStatusBar {{ background: transparent; color: {MUTED}; font-size: 9pt; }}
QStatusBar::item {{ border: none; }}
"""
