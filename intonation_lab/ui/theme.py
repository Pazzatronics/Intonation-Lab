"""Pazzatronics look: the Build-a-Pickup page palette, light only.
Spacing scale is 8 / 16 / 24 and nothing else."""
from __future__ import annotations

from PySide6 import QtGui

S8, S16, S24 = 8, 16, 24

PAPER = "#FAF8F5"
PANEL = "#F1EDE7"
LINE = "#DDD6CC"
MUTED = "#5B6168"
INK = "#1C1E21"
COPPER = "#B5651D"          # accent: outlines, links, highlights
COPPER_DEEP = "#8F4E16"     # filled buttons (white text passes contrast on this one)
COPPER_PRESS = "#7A4212"
COPPER_TINT = "#F6E9DC"
GOOD = "#2E7D32"            # in tune / measured
GOOD_TINT = "#DCEBDD"
AMBER = "#6F5713"           # caution text (darkened from the site's #8A6D1F so it passes contrast)
EDGE = "#7D848B"            # borders of things you can click or type in (3:1 against white)
SOON = "#9AA3AB"            # not measured yet
SHARP = "#B03A2E"           # plays sharp
FLAT = "#2A6592"            # plays flat
WHITE = "#FFFFFF"

RADIUS = 12                 # cards
RADIUS_IN = 8               # controls inside cards

FONT_STACK = '"Segoe UI", "Inter", "DM Sans", "Helvetica Neue", Arial, sans-serif'


def font(px: int = 13, weight: int = 400, tabular: bool = False) -> QtGui.QFont:
    f = QtGui.QFont()
    f.setFamilies(["Segoe UI", "Inter", "DM Sans", "Helvetica Neue", "Arial"])
    f.setPixelSize(px)
    f.setWeight(QtGui.QFont.Weight(weight))
    if tabular:
        try:                                # digits that line up and don't jitter when they change
            f.setFeature(QtGui.QFont.Tag("tnum"), 1)
        except Exception:
            pass
    return f


def qcolor(hex_: str, alpha: float = 1.0) -> QtGui.QColor:
    c = QtGui.QColor(hex_)
    c.setAlphaF(alpha)
    return c


def mix(a: str, b: str, t: float) -> QtGui.QColor:
    ca, cb = QtGui.QColor(a), QtGui.QColor(b)
    t = max(0.0, min(1.0, t))
    return QtGui.QColor(round(ca.red() + (cb.red() - ca.red()) * t),
                        round(ca.green() + (cb.green() - ca.green()) * t),
                        round(ca.blue() + (cb.blue() - ca.blue()) * t))


def luminance(c: QtGui.QColor) -> float:
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(c.red()) + 0.7152 * lin(c.green()) + 0.0722 * lin(c.blue())


def contrast(a: QtGui.QColor, b: QtGui.QColor) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def error_fill(cents: float, full_scale: float, tolerance: float = 1.0) -> QtGui.QColor:
    """Fill colour for an intonation error: green when in tune, blue shading for
    flat, red shading for sharp, stronger the further out it is."""
    if abs(cents) <= tolerance:
        return QtGui.QColor(GOOD_TINT)
    t = abs(cents) / max(full_scale, 1e-6)
    # Five steps a side rather than a smooth ramp: easier to match against the key, and
    # every step is one where the number printed on it passes 4.5:1 (dark ink on the
    # first four, white on the last, which means "at or past the end of the range").
    strength = 0.18 if t < 0.25 else 0.34 if t < 0.5 else 0.52 if t < 0.75 else 0.70 if t < 1.0 else 0.92
    return mix(PAPER, SHARP if cents > 0 else FLAT, strength)


def text_on(bg: QtGui.QColor) -> QtGui.QColor:
    ink, white = QtGui.QColor(INK), QtGui.QColor(WHITE)
    return ink if contrast(ink, bg) >= contrast(white, bg) else white


STYLESHEET = f"""
* {{ font-family: {FONT_STACK}; font-size: 13px; color: {INK}; }}
QMainWindow, QWidget#root, QScrollArea#root {{ background: {PAPER}; }}
QToolTip {{ background: {INK}; color: {PAPER}; border: none; padding: 8px; border-radius: 8px; }}

QFrame#card {{ background: {WHITE}; border: 1px solid {LINE}; border-radius: {RADIUS}px; }}
QLabel#h1 {{ font-size: 20px; font-weight: 600; }}
QLabel#h2 {{ font-size: 13px; font-weight: 600; letter-spacing: 0.4px; color: {MUTED}; }}
QLabel#field {{ font-size: 12px; font-weight: 600; color: {MUTED}; }}
QLabel#muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#body {{ color: {INK}; font-size: 13px; }}
QLabel#bignote {{ font-size: 40px; font-weight: 600; }}
QLabel#status {{ font-size: 14px; font-weight: 600; }}
QLabel#banner {{ background: {COPPER_TINT}; color: {COPPER_PRESS}; border-radius: {RADIUS_IN}px;
                 padding: 8px 16px; font-size: 12px; font-weight: 600; }}

QPushButton {{ min-height: 30px; padding: 0 16px; border-radius: {RADIUS_IN}px; font-weight: 600;
               background: transparent; border: 1px solid {EDGE}; color: {INK}; }}
QPushButton:hover {{ background: {PANEL}; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:disabled {{ color: #6B7178; border-color: {LINE}; background: {PAPER}; }}
QPushButton:focus-visible, QPushButton:focus {{ border: 2px solid {COPPER}; }}
QPushButton[kind="primary"] {{ min-height: 46px; background: {COPPER_DEEP}; color: {WHITE};
               border: 1px solid {COPPER_DEEP}; font-size: 14px; }}
QPushButton[kind="primary"]:hover {{ background: {COPPER_PRESS}; border-color: {COPPER_PRESS}; }}
QPushButton[kind="primary"]:focus {{ border: 2px solid {INK}; }}
QPushButton[kind="text"] {{ border: 1px solid transparent; color: {COPPER_DEEP}; padding: 0 8px; }}
QPushButton[kind="text"]:hover {{ background: {COPPER_TINT}; }}
QPushButton[kind="text"]:focus {{ border: 2px solid {COPPER}; }}
QPushButton[kind="danger"] {{ border: 1px solid transparent; color: {SHARP}; padding: 0 8px; }}
QPushButton[kind="danger"]:hover {{ background: #F6E3E0; }}
QPushButton[kind="danger"]:focus {{ border: 2px solid {SHARP}; }}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ min-height: 30px; padding: 0 8px;
               background: {WHITE}; border: 1px solid {EDGE}; border-radius: {RADIUS_IN}px;
               selection-background-color: {COPPER_TINT}; selection-color: {INK}; }}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {INK}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border: 2px solid {COPPER}; }}
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: #6B7178; background: {PAPER}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {WHITE}; border: 1px solid {LINE}; outline: none;
               selection-background-color: {COPPER_TINT}; selection-color: {INK}; padding: 8px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button
               {{ width: 16px; border: none; background: transparent; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {EDGE}; border-radius: 4px;
               background: {WHITE}; }}
QCheckBox::indicator:checked {{ background: {COPPER_DEEP}; border-color: {COPPER_DEEP}; }}
QCheckBox:focus {{ outline: none; }}
QCheckBox::indicator:focus {{ border: 2px solid {COPPER}; }}

QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {COPPER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -7px 0; border-radius: 8px;
               background: {WHITE}; border: 2px solid {COPPER_DEEP}; }}
QSlider::handle:horizontal:focus {{ border: 2px solid {INK}; }}

QTabWidget::pane {{ border: none; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{ padding: 8px 16px; margin-right: 8px; border: none; color: {MUTED}; font-weight: 600;
               border-bottom: 2px solid transparent; background: transparent; }}
QTabBar::tab:hover {{ color: {INK}; }}
QTabBar::tab:selected {{ color: {INK}; border-bottom: 2px solid {COPPER}; }}
QTabBar::tab:focus {{ color: {COPPER_DEEP}; }}

QTableWidget {{ background: {WHITE}; border: none; gridline-color: transparent; outline: none; }}
QTableWidget::item {{ padding: 0 8px; border-bottom: 1px solid {PANEL}; }}
QTableWidget::item:selected {{ background: {COPPER_TINT}; color: {INK}; }}
QHeaderView::section {{ background: {WHITE}; color: {MUTED}; font-size: 12px; font-weight: 600;
               border: none; border-bottom: 1px solid {LINE}; padding: 8px; }}
QTableCornerButton::section {{ background: {WHITE}; border: none; }}

QScrollBar:vertical {{ width: 8px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ height: 8px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 4px; min-width: 24px; }}

QListWidget {{ background: {WHITE}; border: none; outline: none; }}
QListWidget::item {{ padding: 8px 16px; border-radius: {RADIUS_IN}px; }}
QListWidget::item:selected {{ background: {COPPER_TINT}; color: {INK}; }}
QMenu {{ background: {WHITE}; border: 1px solid {LINE}; border-radius: {RADIUS_IN}px; padding: 8px; }}
QMenu::item {{ padding: 8px 16px; border-radius: 4px; }}
QMenu::item:selected {{ background: {COPPER_TINT}; color: {INK}; }}
"""
