"""Painted read-outs: the tuner needle, the life-of-a-note curve, the overtone bars."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from .. import dsp
from . import theme as T

MINUS = "\u2212"


def signed(v: float, digits: int = 1) -> str:
    s = f"{v:+.{digits}f}"
    if float(s) == 0:
        s = s.replace("-", "+")
    return s.replace("-", MINUS)


class TunerMeter(QtWidgets.QWidget):
    """-50 .. +50 cents around the target note."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 72)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self._cents: float | None = None
        self._shown = 0.0
        self._progress = 0.0
        self._alpha = 0.0
        self.setAccessibleName("Tuner: how far the note is from its target, in cents")

    def set_reading(self, cents: float | None) -> None:
        self._cents = cents
        if cents is not None:
            c = max(-55.0, min(55.0, cents))
            self._shown += (c - self._shown) * 0.45            # ease toward the reading
            self._alpha = min(1.0, self._alpha + 0.34)
        else:
            self._alpha = max(0.0, self._alpha - 0.12)
        self.update()

    def set_progress(self, p: float) -> None:
        self._progress = p
        self.update()

    def reset(self) -> None:
        self._cents, self._alpha, self._progress = None, 0.0, 0.0
        self.update()

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w = self.width()
        pad, y, h = 16, 16, 16
        span = w - 2 * pad

        def x_of(c: float) -> float:
            return pad + span * (c + 50) / 100

        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(T.PANEL))
        p.drawRoundedRect(QtCore.QRectF(pad, y, span, h), 8, 8)
        p.setBrush(QtGui.QColor(T.GOOD_TINT))                  # +/- 2 cents: call it in tune
        p.drawRect(QtCore.QRectF(x_of(-2), y, x_of(2) - x_of(-2), h))
        p.setFont(T.font(12, 500, tabular=True))
        for c in range(-50, 51, 10):
            x = x_of(c)
            major = c % 20 == 0 or c in (-50, 50)
            p.setPen(QtGui.QPen(QtGui.QColor(T.INK if c == 0 else T.SOON), 1.5 if c == 0 else 1))
            if c not in (-50, 50):
                p.drawLine(QtCore.QPointF(x, y + (0 if c == 0 else 4)), QtCore.QPointF(x, y + h - (0 if c == 0 else 4)))
            if major:
                p.setPen(QtGui.QColor(T.MUTED))
                txt = "0" if c == 0 else signed(c, 0)
                p.drawText(QtCore.QRectF(x - 24, y + h + 8, 48, 16), Qt.AlignCenter, txt)
        p.setPen(QtGui.QColor(T.MUTED))
        p.drawText(QtCore.QRectF(pad, 0, 80, 14), Qt.AlignLeft | Qt.AlignVCenter, "flat")
        p.drawText(QtCore.QRectF(w - pad - 80, 0, 80, 14), Qt.AlignRight | Qt.AlignVCenter, "sharp")

        if self._progress > 0:                                 # capture progress
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(T.LINE))
            p.drawRoundedRect(QtCore.QRectF(pad, y + h + 28, span, 4), 2, 2)
            p.setBrush(QtGui.QColor(T.COPPER_DEEP))
            p.drawRoundedRect(QtCore.QRectF(pad, y + h + 28, max(4.0, span * self._progress), 4), 2, 2)

        if self._alpha > 0.02:
            c = self._shown
            col = T.GOOD if abs(c) <= 2 else (T.SHARP if c > 0 else T.FLAT)
            p.setPen(QtGui.QPen(QtGui.QColor(T.WHITE), 2))
            p.setBrush(T.qcolor(col, self._alpha))
            p.drawRoundedRect(QtCore.QRectF(x_of(max(-50, min(50, c))) - 4, y - 6, 8, h + 12), 4, 4)


class ContourPlot(QtWidgets.QWidget):
    """Pitch over the life of one plucked note: sharp at the attack, settling after."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 144)
        self.t: list = []
        self.c: list = []
        self.setAccessibleName("Pitch of the note over time after the pluck")

    def set_data(self, t: list, c: list) -> None:
        self.t, self.c = list(t or []), list(c or [])
        self.update()

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 40, 8, 24, 24
        pw, ph = w - left - right, h - top - bottom
        p.setFont(T.font(12, 500, tabular=True))
        if len(self.t) < 3:
            p.setPen(QtGui.QColor(T.MUTED))
            p.drawText(self.rect().adjusted(8, 8, -8, -8), Qt.AlignCenter | Qt.TextWordWrap,
                       "Capture this note to see how its pitch\nsettles after the pluck.")
            return
        t_max = 1.5
        # scale to the note itself, not to the pick click in the first hundredth of a second
        body = [abs(c) for t, c in zip(self.t, self.c) if t >= 0.02] or [0.0]
        span = float(next((x for x in (4, 6, 10, 15, 25, 40, 60) if max(body) * 1.1 <= x), 60))

        def X(t):
            return left + pw * max(0.0, min(t_max, t)) / t_max

        def Y(c):
            return top + ph * (0.5 - 0.5 * max(-span, min(span, c)) / span)

        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(T.COPPER_TINT))
        p.drawRect(QtCore.QRectF(X(dsp.ATTACK_WINDOW[0]), top, X(dsp.ATTACK_WINDOW[1]) - X(dsp.ATTACK_WINDOW[0]), ph))
        p.setBrush(QtGui.QColor(T.GOOD_TINT))
        p.drawRect(QtCore.QRectF(X(dsp.SETTLE_WINDOW[0]), top, X(dsp.SETTLE_WINDOW[1]) - X(dsp.SETTLE_WINDOW[0]), ph))
        p.setPen(QtGui.QPen(QtGui.QColor(T.LINE), 1))
        p.drawLine(QtCore.QPointF(left, Y(0)), QtCore.QPointF(left + pw, Y(0)))
        p.drawLine(QtCore.QPointF(left, top), QtCore.QPointF(left, top + ph))
        p.setPen(QtGui.QColor(T.MUTED))
        for c in (span, 0.0, -span):
            p.drawText(QtCore.QRectF(0, Y(c) - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter,
                       "0" if c == 0 else signed(c, 0))
        for t in (0.0, 0.5, 1.0, 1.5):
            p.drawText(QtCore.QRectF(X(t) - 24, top + ph + 4, 48, 16), Qt.AlignCenter, f"{t:g} s")
        p.setPen(QtGui.QColor(T.COPPER_PRESS))
        p.drawText(QtCore.QRectF(X(dsp.ATTACK_WINDOW[0]), 2, 80, 18), Qt.AlignLeft | Qt.AlignVCenter, "attack")
        p.setPen(QtGui.QColor(T.GOOD))
        p.drawText(QtCore.QRectF(X(dsp.SETTLE_WINDOW[0]), 2, 200, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   "settled: the value used")
        path = QtGui.QPainterPath()
        for i, (t, c) in enumerate(zip(self.t, self.c)):
            pt = QtCore.QPointF(X(t), Y(c))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        p.setBrush(Qt.NoBrush)
        p.setPen(QtGui.QPen(QtGui.QColor(T.INK), 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)


class OvertonePlot(QtWidgets.QWidget):
    """How sharp each overtone runs against an exact multiple of the fundamental."""
    NAMES = ["Fundamental", "2nd harmonic", "3rd harmonic", "4th harmonic", "5th harmonic"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(280, 144)
        self.cents: list = []
        self.db: list = []
        self.setAccessibleName("Overtone stretch in cents")

    def set_data(self, cents: list, db: list) -> None:
        self.cents, self.db = list(cents or []), list(db or [])
        self.update()

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w = self.width()
        p.setFont(T.font(12, 500, tabular=True))
        if not self.cents:
            p.setPen(QtGui.QColor(T.MUTED))
            p.drawText(self.rect().adjusted(8, 8, -8, -8), Qt.AlignCenter | Qt.TextWordWrap,
                       "Capture this note to see how far\nits overtones run sharp.")
            return
        vals = [v for v in self.cents if v is not None]
        top = max(2.0, max(abs(v) for v in vals) if vals else 2.0)
        name_w, val_w, row_h = 104, 72, 24
        bar_x, bar_w = name_w, w - name_w - val_w - 8
        zero = bar_x + (bar_w * 0.15 if min(vals + [0]) < 0 else 0)
        for i, name in enumerate(self.NAMES):
            y = 8 + i * row_h
            p.setPen(QtGui.QColor(T.MUTED))
            p.drawText(QtCore.QRectF(0, y, name_w - 8, 16), Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(T.PANEL))
            p.drawRoundedRect(QtCore.QRectF(bar_x, y + 4, bar_w, 8), 4, 4)
            v = self.cents[i] if i < len(self.cents) else None
            if v is None:
                p.setPen(QtGui.QColor(T.MUTED))
                p.drawText(QtCore.QRectF(bar_x + bar_w + 8, y, val_w, 16), Qt.AlignLeft | Qt.AlignVCenter,
                           "too quiet" if i < len(self.cents) else "out of range")
                continue
            length = (bar_x + bar_w - zero) * min(1.0, abs(v) / top)
            p.setBrush(QtGui.QColor(T.GOOD if i == 0 else (T.SHARP if v >= 0 else T.FLAT)))
            if i == 0:
                p.drawEllipse(QtCore.QPointF(zero + 4, y + 8), 4, 4)
            elif v >= 0:
                p.drawRoundedRect(QtCore.QRectF(zero, y + 4, max(8.0, length), 8), 4, 4)
            else:
                p.drawRoundedRect(QtCore.QRectF(zero - max(8.0, length), y + 4, max(8.0, length), 8), 4, 4)
            p.setPen(QtGui.QColor(T.INK))
            p.drawText(QtCore.QRectF(bar_x + bar_w + 8, y, val_w, 16), Qt.AlignLeft | Qt.AlignVCenter,
                       "reference" if i == 0 else f"{signed(v, 2)} \u00a2")


class NeckPlot(QtWidgets.QWidget):
    """Error against fret number, one line per string. The string you are working
    on is drawn bold; the others stay grey so six lines never turn into a tangle."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 160)
        self.series: dict[int, list[tuple[int, float]]] = {}
        self.labels: dict[int, str] = {}
        self.highlight = 0
        self.n_frets = 22
        self.fit: tuple[float, float] | None = None
        self.caption = ""
        self.setAccessibleName("Intonation error against fret number for each string")

    def set_data(self, series, labels, highlight, n_frets, fit, caption) -> None:
        self.series, self.labels, self.highlight = series, labels, highlight
        self.n_frets, self.fit, self.caption = n_frets, fit, caption
        self.update()

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setFont(T.font(12, 500, tabular=True))
        pts = [v for s in self.series.values() for _, v in s]
        if len(pts) < 2:
            p.setPen(QtGui.QColor(T.MUTED))
            p.drawText(self.rect().adjusted(8, 8, -8, -8), Qt.AlignCenter | Qt.TextWordWrap,
                       "Capture a few notes on a string to see how its error changes along the neck.\n"
                       "A line that climbs toward the body means the saddle wants to go back.")
            return
        left, right, top, bottom = 48, 56, 24, 24
        pw, ph = w - left - right, h - top - bottom
        peak = max(abs(v) for v in pts)
        span = float(next((x for x in (2, 4, 6, 10, 16, 20, 30, 40, 60) if peak * 1.08 <= x), 80))

        def X(f):
            return left + pw * f / max(1, self.n_frets)

        def Y(c):
            return top + ph * (0.5 - 0.5 * max(-span, min(span, c)) / span)

        p.setPen(QtGui.QColor(T.MUTED))
        p.drawText(QtCore.QRectF(left, 0, pw, 18), Qt.AlignLeft | Qt.AlignVCenter, self.caption)
        for c in (span, span / 2, 0.0, -span / 2, -span):
            p.setPen(QtGui.QPen(QtGui.QColor(T.SOON if c == 0 else T.PANEL), 1))
            p.drawLine(QtCore.QPointF(left, Y(c)), QtCore.QPointF(left + pw, Y(c)))
            p.setPen(QtGui.QColor(T.MUTED))
            p.drawText(QtCore.QRectF(0, Y(c) - 8, left - 8, 16), Qt.AlignRight | Qt.AlignVCenter,
                       "0" if c == 0 else signed(c, 0 if span >= 4 else 1))
        for f in (0, 3, 5, 7, 9, 12, 15, 17, 19, 21, 24):
            if f <= self.n_frets:
                p.drawText(QtCore.QRectF(X(f) - 24, top + ph + 4, 48, 16), Qt.AlignCenter, "Open" if f == 0 else str(f))

        ends = []
        order = [s for s in self.series if s != self.highlight] + [s for s in self.series if s == self.highlight]
        for s in order:
            data = self.series[s]
            if not data:
                continue
            hot = s == self.highlight
            col = QtGui.QColor(T.COPPER_DEEP if hot else T.SOON)
            path = QtGui.QPainterPath()
            for i, (f, v) in enumerate(data):
                pt = QtCore.QPointF(X(f), Y(v))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            p.setBrush(Qt.NoBrush)
            p.setPen(QtGui.QPen(col, 2.25 if hot else 1.25, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
            p.setPen(QtGui.QPen(QtGui.QColor(T.WHITE), 1))
            p.setBrush(col)
            for f, v in data:
                p.drawEllipse(QtCore.QPointF(X(f), Y(v)), 3.5 if hot else 2.5, 3.5 if hot else 2.5)
            ends.append([Y(data[-1][1]), X(data[-1][0]), s, hot])
        if self.fit is not None:                     # the nut + saddle model for the bold string
            a, b = self.fit
            path = QtGui.QPainterPath()
            for i, f in enumerate(range(1, self.n_frets + 1)):
                pt = QtCore.QPointF(X(f), Y(a + b * (2.0 ** (f / 12.0) - 1.0)))
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            p.setBrush(Qt.NoBrush)
            p.setPen(QtGui.QPen(QtGui.QColor(T.COPPER), 1.25, Qt.DashLine))
            p.drawPath(path)
        ends.sort(key=lambda e: e[0])                 # keep the end labels from sitting on each other
        for i in range(1, len(ends)):
            if ends[i][0] - ends[i - 1][0] < 14:
                ends[i][0] = ends[i - 1][0] + 14
        for y, x, s, hot in ends:
            p.setFont(T.font(12, 600 if hot else 500, tabular=True))
            p.setPen(QtGui.QColor(T.COPPER_DEEP if hot else T.MUTED))
            p.drawText(QtCore.QRectF(x + 8, y - 8, right - 8, 16), Qt.AlignLeft | Qt.AlignVCenter, self.labels.get(s, ""))
