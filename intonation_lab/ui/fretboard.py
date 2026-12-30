"""The fretboard map: one cell per string and fret, coloured by intonation error."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from . import theme as T

GUTTER = 64          # string labels
HEAD = 24            # fret numbers
FOOT = 24            # inlay dots
NUT = 8
INLAYS = {3: 1, 5: 1, 7: 1, 9: 1, 12: 2, 15: 1, 17: 1, 19: 1, 21: 1, 24: 2}


@dataclass
class Cell:
    cents: float | None = None      # drives the colour (always cents, whatever unit is shown)
    text: str = ""
    state: str = "idle"             # measured | pending | idle | needs_open
    tip: str = ""


class FretboardWidget(QtWidgets.QWidget):
    targetChanged = QtCore.Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.n_strings, self.n_frets = 6, 22
        self.labels: list[tuple[int, str]] = []
        self.cells: dict[tuple[int, int], Cell] = {}
        self.full_scale = 10.0
        self.target: tuple[int, int] | None = (0, 0)
        self.progress = 0.0
        self.listening = False
        self._hover: tuple[int, int] | None = None
        self._pulse_cell: tuple[int, int] | None = None
        self._pulse = 1.0
        self._pulse_anim = QtCore.QVariantAnimation(self)
        self._pulse_anim.setDuration(280)
        self._pulse_anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.valueChanged.connect(self._on_pulse)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(HEAD + 6 * 28 + FOOT)
        self.setMaximumHeight(HEAD + 6 * 44 + FOOT)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self.setAccessibleName("Fretboard intonation map")

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(960, HEAD + self.n_strings * 36 + FOOT)

    # --------------------------------------------------------------- data in
    def configure(self, n_strings: int, n_frets: int, labels: list[tuple[int, str]]) -> None:
        self.n_strings, self.n_frets, self.labels = n_strings, n_frets, labels
        self.update()

    def set_cells(self, cells: dict[tuple[int, int], Cell], full_scale: float) -> None:
        self.cells, self.full_scale = cells, full_scale
        self.update()

    def set_target(self, target: tuple[int, int] | None) -> None:
        self.target = target
        self.progress = 0.0
        self.update()

    def set_progress(self, p: float, listening: bool) -> None:
        if abs(p - self.progress) > 1e-3 or listening != self.listening:
            self.progress, self.listening = p, listening
            self.update()

    def pulse(self, s: int, fret: int) -> None:
        self._pulse_cell = (s, fret)
        self._pulse_anim.stop()
        self._pulse_anim.start()

    def _on_pulse(self, v) -> None:
        self._pulse = float(v)
        self.update()

    # --------------------------------------------------------------- geometry
    def _metrics(self):
        col_w = (self.width() - GUTTER - NUT) / (self.n_frets + 1)
        row_h = max(24.0, min(48.0, (self.height() - HEAD - FOOT) / self.n_strings))
        return col_w, row_h

    def _rect(self, s: int, fret: int) -> QtCore.QRectF:
        col_w, row_h = self._metrics()
        row = self.n_strings - 1 - s                  # thin string on top, like tab
        x = GUTTER + fret * col_w + (NUT if fret > 0 else 0)
        return QtCore.QRectF(x + 1, HEAD + row * row_h + 1, col_w - 2, row_h - 2)

    def _cell_at(self, pos: QtCore.QPointF) -> tuple[int, int] | None:
        col_w, row_h = self._metrics()
        x, y = pos.x() - GUTTER, pos.y() - HEAD
        if x < 0 or y < 0:
            return None
        if x > col_w:
            x -= NUT
        fret, row = int(x // col_w), int(y // row_h)
        if 0 <= fret <= self.n_frets and 0 <= row < self.n_strings:
            return (self.n_strings - 1 - row, fret)
        return None

    # ------------------------------------------------------------ interaction
    def mouseMoveEvent(self, ev) -> None:
        c = self._cell_at(ev.position())
        if c != self._hover:
            self._hover = c
            self.setCursor(Qt.PointingHandCursor if c else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, ev) -> None:
        self._hover = None
        self.update()

    def mousePressEvent(self, ev) -> None:
        c = self._cell_at(ev.position())
        self.setFocus()
        if c:
            self.targetChanged.emit(*c)

    def keyPressEvent(self, ev) -> None:
        if self.target is None:
            return super().keyPressEvent(ev)
        s, f = self.target
        move = {Qt.Key_Left: (0, -1), Qt.Key_Right: (0, 1), Qt.Key_Up: (1, 0), Qt.Key_Down: (-1, 0)}.get(ev.key())
        if move is None:
            return super().keyPressEvent(ev)
        s = max(0, min(self.n_strings - 1, s + move[0]))
        f = max(0, min(self.n_frets, f + move[1]))
        self.targetChanged.emit(s, f)

    def event(self, ev) -> bool:
        if ev.type() == QtCore.QEvent.ToolTip:
            c = self._cell_at(QtCore.QPointF(ev.pos()))
            cell = self.cells.get(c) if c else None
            if cell and cell.tip:
                QtWidgets.QToolTip.showText(ev.globalPos(), cell.tip, self)
            else:
                QtWidgets.QToolTip.hideText()
            return True
        return super().event(ev)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        col_w, row_h = self._metrics()

        # header: fret numbers
        p.setFont(T.font(12, 500, tabular=True))
        p.setPen(QtGui.QColor(T.MUTED))
        for fret in range(self.n_frets + 1):
            r = self._rect(0, fret)
            p.drawText(QtCore.QRectF(r.left(), 0, r.width(), HEAD - 4), Qt.AlignCenter,
                       "Open" if fret == 0 else str(fret))
        # string labels
        for s in range(self.n_strings):
            r = self._rect(s, 0)
            num, note = self.labels[s] if s < len(self.labels) else (self.n_strings - s, "")
            p.setFont(T.font(12, 500, tabular=True))
            p.setPen(QtGui.QColor(T.MUTED))
            p.drawText(QtCore.QRectF(0, r.top(), 16, r.height()), Qt.AlignVCenter | Qt.AlignLeft, str(num))
            p.setFont(T.font(13, 600))
            p.setPen(QtGui.QColor(T.INK))
            p.drawText(QtCore.QRectF(16, r.top(), GUTTER - 24, r.height()), Qt.AlignVCenter | Qt.AlignLeft, note)
        # nut
        top = HEAD + 1
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(T.MUTED))
        p.drawRoundedRect(QtCore.QRectF(GUTTER + col_w + 2, top, 4, row_h * self.n_strings - 2), 2, 2)
        # inlay dots
        p.setBrush(QtGui.QColor(T.SOON))
        for fret, count in INLAYS.items():
            if fret > self.n_frets:
                continue
            r = self._rect(0, fret)
            cy = HEAD + row_h * self.n_strings + FOOT / 2
            for k in range(count):
                dx = (k - (count - 1) / 2) * 8
                p.drawEllipse(QtCore.QPointF(r.center().x() + dx, cy), 2.5, 2.5)

        # cells
        for s in range(self.n_strings):
            for fret in range(self.n_frets + 1):
                self._paint_cell(p, s, fret, self.cells.get((s, fret), Cell()))

        # target outline on top of everything
        if self.target is not None:
            r = self._rect(*self.target)
            p.setBrush(Qt.NoBrush)
            p.setPen(QtGui.QPen(QtGui.QColor(T.COPPER_DEEP), 2))
            p.drawRoundedRect(r.adjusted(0, 0, 0, 0), 4, 4)
            tri = QtGui.QPolygonF([r.topLeft() + QtCore.QPointF(1, 1), r.topLeft() + QtCore.QPointF(9, 1),
                                   r.topLeft() + QtCore.QPointF(1, 9)])
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(T.COPPER_DEEP))
            p.drawPolygon(tri)
            if self.progress > 0:
                bar = QtCore.QRectF(r.left() + 2, r.bottom() - 5, (r.width() - 4) * self.progress, 3)
                p.drawRoundedRect(bar, 1.5, 1.5)
            if self.hasFocus():
                p.setBrush(Qt.NoBrush)
                p.setPen(QtGui.QPen(QtGui.QColor(T.COPPER), 2, Qt.DotLine))
                p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 6, 6)

        # capture pulse
        if self._pulse_cell is not None and self._pulse < 1.0:
            r = self._rect(*self._pulse_cell)
            grow = 8 * self._pulse
            p.setBrush(Qt.NoBrush)
            p.setPen(QtGui.QPen(T.qcolor(T.GOOD, 1.0 - self._pulse), 2))
            p.drawRoundedRect(r.adjusted(-grow, -grow, grow, grow), 4 + grow, 4 + grow)

    def _paint_cell(self, p: QtGui.QPainter, s: int, fret: int, cell: Cell) -> None:
        r = self._rect(s, fret)
        hover = self._hover == (s, fret)
        if cell.state == "measured" and cell.cents is not None:
            fill = T.error_fill(cell.cents, self.full_scale)
            if fret == 0:
                # the open string is a tuning check, not an intonation value: outlined, not filled
                edge = T.GOOD if abs(cell.cents) <= 1.0 else (T.SHARP if cell.cents > 0 else T.FLAT)
                p.setBrush(QtGui.QColor(T.WHITE))
                p.setPen(QtGui.QPen(QtGui.QColor(edge), 1.5))
                p.drawRoundedRect(r.adjusted(0.75, 0.75, -0.75, -0.75), 4, 4)
                fg = QtGui.QColor(T.INK)
            else:
                p.setPen(QtGui.QPen(QtGui.QColor(T.INK), 1) if hover else Qt.NoPen)
                p.setBrush(fill)
                p.drawRoundedRect(r, 4, 4)
                fg = T.text_on(fill)
            self._fit_text(p, r, cell.text, fg, 600)
        elif cell.state == "needs_open":
            p.setBrush(QtGui.QColor(T.WHITE))
            p.setPen(QtGui.QPen(QtGui.QColor(T.AMBER), 1, Qt.DashLine))
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
            self._fit_text(p, r, "open?", QtGui.QColor(T.AMBER), 600)
        elif cell.state == "pending":
            p.setBrush(QtGui.QColor(T.PANEL))
            p.setPen(QtGui.QPen(QtGui.QColor(T.SOON), 1) if hover else Qt.NoPen)
            p.drawRoundedRect(r, 4, 4)
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(QtGui.QPen(QtGui.QColor(T.SOON if hover else T.PANEL), 1))
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)

    @staticmethod
    def _fit_text(p: QtGui.QPainter, r: QtCore.QRectF, text: str, color: QtGui.QColor, weight: int) -> None:
        for px in (12, 11, 10):
            f = T.font(px, weight, tabular=True)
            if QtGui.QFontMetricsF(f).horizontalAdvance(text) <= r.width() - 4 or px == 10:
                p.setFont(f)
                break
        p.setPen(color)
        p.drawText(r, Qt.AlignCenter, text)


class Legend(QtWidgets.QWidget):
    """Colour key for the map."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.full_scale = 10.0
        self.setFixedSize(352, 32)
        self.setAccessibleName("Colour key: blue is flat, green is in tune, red is sharp")

    def set_scale(self, v: float) -> None:
        self.full_scale = v
        self.update()

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        n, w, x0 = 11, 14, 88                     # five steps flat, in tune, five steps sharp
        for i in range(n):
            k = i - 5
            c = 0.0 if k == 0 else (abs(k) - 0.5) / 4 * self.full_scale * (1 if k > 0 else -1)
            p.setPen(Qt.NoPen)
            p.setBrush(T.error_fill(c, self.full_scale, tolerance=1e-9))
            p.drawRoundedRect(QtCore.QRectF(x0 + i * (w + 2), 2, w, 12), 3, 3)
        p.setFont(T.font(12, 500, tabular=True))
        p.setPen(QtGui.QColor(T.MUTED))
        right = x0 + n * (w + 2)
        p.drawText(QtCore.QRectF(0, 0, x0 - 8, 16), Qt.AlignRight | Qt.AlignVCenter, "Flat")
        p.drawText(QtCore.QRectF(right + 6, 0, 64, 16), Qt.AlignLeft | Qt.AlignVCenter, "Sharp")
        fs = f"{self.full_scale:g}"
        p.drawText(QtCore.QRectF(0, 16, x0 + 30, 16), Qt.AlignRight | Qt.AlignVCenter, f"\u2212{fs} \u00a2 or more")
        p.drawText(QtCore.QRectF(x0 + 30, 16, right - x0 - 62, 16), Qt.AlignCenter, "in tune")
        p.drawText(QtCore.QRectF(right - 32, 16, 128, 16), Qt.AlignLeft | Qt.AlignVCenter, f"+{fs} \u00a2 or more")
