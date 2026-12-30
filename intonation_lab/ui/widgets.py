"""Small reusable pieces: buttons with a press, segmented switch, level bar,
toast with Undo, command menu."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from . import theme as T

EASE = QtCore.QEasingCurve.OutCubic
DUR = 250


def card(parent=None) -> QtWidgets.QFrame:
    f = QtWidgets.QFrame(parent)
    f.setObjectName("card")
    return f


def label(text: str, name: str = "body", wrap: bool = False) -> QtWidgets.QLabel:
    lb = QtWidgets.QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def field(title: str, widget: QtWidgets.QWidget, hint: str = "") -> QtWidgets.QWidget:
    """Label above the input, 8 px apart; optional hint underneath."""
    box = QtWidgets.QWidget()
    lay = QtWidgets.QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(T.S8)
    lb = label(title, "field")
    lb.setBuddy(widget)
    lay.addWidget(lb)
    lay.addWidget(widget)
    if hint:
        lay.addWidget(label(hint, "muted", wrap=True))
    return box


class ElidedLabel(QtWidgets.QLabel):
    """A label that shortens itself with an ellipsis instead of being cut off."""

    def __init__(self, text: str = "", name: str = "body", parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self._full = text
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(64)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._elide()

    def _elide(self) -> None:
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(8, self.width() - 2)))


class PressButton(QtWidgets.QPushButton):
    """A button that gives a little under the finger: scales to 0.96, springs back."""

    def __init__(self, text: str = "", kind: str = "", shortcut_hint: str = "", parent=None):
        super().__init__(parent)
        self._base = text
        self._hint = shortcut_hint
        self._scale = 1.0
        if kind:
            self.setProperty("kind", kind)
        self.setCursor(Qt.PointingHandCursor)
        self._anim = QtCore.QVariantAnimation(self)
        self._anim.valueChanged.connect(self._set_scale)
        self.pressed.connect(lambda: self._go(0.96, 90, EASE))
        self.released.connect(lambda: self._go(1.0, 220, QtCore.QEasingCurve.OutBack))
        self.set_label(text)

    def set_label(self, text: str) -> None:
        self._base = text
        self.setText(f"{text}   {self._hint}" if self._hint else text)
        self.setAccessibleName(text)

    def _go(self, to: float, ms: int, curve) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._scale)
        self._anim.setEndValue(to)
        self._anim.setDuration(ms)
        self._anim.setEasingCurve(curve)
        self._anim.start()

    def _set_scale(self, v) -> None:
        self._scale = float(v)
        self.update()

    def paintEvent(self, ev) -> None:
        if abs(self._scale - 1.0) < 1e-3:
            return super().paintEvent(ev)
        p = QtWidgets.QStylePainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        c = QtCore.QPointF(self.rect().center())
        p.translate(c)
        p.scale(self._scale, self._scale)
        p.translate(-c)
        opt = QtWidgets.QStyleOptionButton()
        self.initStyleOption(opt)
        p.drawControl(QtWidgets.QStyle.CE_PushButton, opt)


class ChevronButton(PressButton):
    """Previous / next arrow drawn as a 1.75 px stroke, with a text name for screen readers."""

    def __init__(self, direction: int, name: str, parent=None):
        super().__init__("", "", "", parent)
        self._dir = direction
        self.setFixedSize(32, 32)
        self.setAccessibleName(name)
        self.setToolTip(name)

    def paintEvent(self, ev) -> None:
        super().paintEvent(ev)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        pen = QtGui.QPen(QtGui.QColor(T.INK), 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        cx, cy, d = self.width() / 2, self.height() / 2, 4 * self._dir
        p.drawPolyline([QtCore.QPointF(cx - d / 2, cy - 5), QtCore.QPointF(cx + d / 2, cy),
                        QtCore.QPointF(cx - d / 2, cy + 5)])


class Segmented(QtWidgets.QWidget):
    """A row of mutually exclusive choices. The chosen one gets a border, bold text
    and a tick, so it never relies on colour alone."""
    changed = QtCore.Signal(str)

    def __init__(self, options: list[tuple[str, str]], tips: dict | None = None, parent=None):
        super().__init__(parent)
        self._opts = options
        self._tips = tips or {}
        self._value = options[0][0]
        self._hover = -1
        self._pill_x = 0.0
        self._anim = QtCore.QVariantAnimation(self)
        self._anim.setDuration(DUR)
        self._anim.setEasingCurve(EASE)
        self._anim.valueChanged.connect(self._slide)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        fm = QtGui.QFontMetrics(T.font(12, 600))
        self._seg_w = max(fm.horizontalAdvance(lbl) for _, lbl in options) + 16 + 16 + 8
        self.setFixedSize(self._seg_w * len(options) + 4, 32)
        self.setAccessibleName(" / ".join(lbl for _, lbl in options))

    def value(self) -> str:
        return self._value

    def _index(self) -> int:
        return [k for k, _ in self._opts].index(self._value)

    def set_value(self, key: str, animate: bool = True, emit: bool = False) -> None:
        if key not in [k for k, _ in self._opts]:
            return
        self._value = key
        target = float(self._index() * self._seg_w)
        if animate and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._pill_x)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._pill_x = target
        self.update()
        if emit:
            self.changed.emit(key)

    def _slide(self, v) -> None:
        self._pill_x = float(v)
        self.update()

    def _at(self, x: float) -> int:
        return max(0, min(len(self._opts) - 1, int((x - 2) // self._seg_w)))

    def mouseMoveEvent(self, ev) -> None:
        i = self._at(ev.position().x())
        if i != self._hover:
            self._hover = i
            self.setToolTip(self._tips.get(self._opts[i][0], ""))
            self.update()

    def leaveEvent(self, ev) -> None:
        self._hover = -1
        self.update()

    def mousePressEvent(self, ev) -> None:
        self.set_value(self._opts[self._at(ev.position().x())][0], emit=True)

    def keyPressEvent(self, ev) -> None:
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(ev.key())
        if step is None:
            return super().keyPressEvent(ev)
        i = (self._index() + step) % len(self._opts)
        self.set_value(self._opts[i][0], emit=True)

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(T.PANEL))
        p.drawRoundedRect(r, 8, 8)
        pill = QtCore.QRectF(2 + self._pill_x, 2, self._seg_w, self.height() - 4)
        p.setBrush(QtGui.QColor(T.WHITE))
        p.setPen(QtGui.QPen(QtGui.QColor(T.COPPER if self.hasFocus() else T.EDGE),
                            2 if self.hasFocus() else 1))
        p.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        for i, (key, text) in enumerate(self._opts):
            seg = QtCore.QRectF(2 + i * self._seg_w, 2, self._seg_w, self.height() - 4)
            on = key == self._value
            p.setFont(T.font(12, 600 if on else 500))
            p.setPen(QtGui.QColor(T.INK if on or i == self._hover else T.MUTED))
            tw = p.fontMetrics().horizontalAdvance(text)
            x0 = seg.center().x() - tw / 2 + (8 if on else 0)
            p.drawText(QtCore.QRectF(x0, seg.top(), tw + 2, seg.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
            if on:
                pen = QtGui.QPen(QtGui.QColor(T.COPPER_DEEP), 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                p.setPen(pen)
                cx, cy = x0 - 12, seg.center().y()
                p.drawPolyline([QtCore.QPointF(cx - 4, cy), QtCore.QPointF(cx - 1, cy + 3),
                                QtCore.QPointF(cx + 4, cy - 3.5)])


class LevelBar(QtWidgets.QWidget):
    """Input level, -72 to 0 dBFS, with the capture gate marked."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(24)
        self._db, self._gate, self._clip = -120.0, -62.0, False
        self.setAccessibleName("Input level")

    def set_level(self, db: float, gate: float, clip: bool) -> None:
        self._db = max(db, self._db - 2.5) if db < self._db else db       # quick up, easy down
        self._gate, self._clip = gate, clip
        self.update()

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), 8
        y = 0
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(T.PANEL))
        p.drawRoundedRect(QtCore.QRectF(0, y, w, h), 4, 4)
        frac = max(0.0, min(1.0, (self._db + 72) / 72))
        col = T.SHARP if self._clip or self._db > -3 else (T.GOOD if self._db > self._gate else T.SOON)
        p.setBrush(QtGui.QColor(col))
        if frac > 0.01:
            p.drawRoundedRect(QtCore.QRectF(0, y, max(8.0, w * frac), h), 4, 4)
        gx = w * max(0.0, min(1.0, (self._gate + 72) / 72))
        p.setPen(QtGui.QPen(QtGui.QColor(T.MUTED), 1))
        p.drawLine(QtCore.QPointF(gx, y - 0), QtCore.QPointF(gx, y + h))
        p.setFont(T.font(12, 500, tabular=True))
        p.setPen(QtGui.QColor(T.SHARP if self._clip else T.MUTED))
        txt = "Clipping. Turn the interface gain down." if self._clip else (
            f"{self._db:.0f} dBFS".replace("-", "\u2212") if self._db > -100 else "No signal yet")
        p.drawText(QtCore.QRectF(0, 10, w, 14), Qt.AlignLeft | Qt.AlignVCenter, txt)


class Toast(QtWidgets.QFrame):
    """Confirmation that slides up from the bottom edge, with an optional Undo."""

    def __init__(self, parent: QtWidgets.QWidget):
        super().__init__(parent)
        self.setStyleSheet(f"QFrame {{ background: {T.INK}; border-radius: 12px; }}"
                           f"QLabel {{ color: {T.PAPER}; font-weight: 600; background: transparent; }}"
                           f"QPushButton {{ color: #F0B77E; border: 1px solid transparent; background: transparent;"
                           f" padding: 0 8px; min-height: 30px; }}"
                           f"QPushButton:hover {{ background: #33363A; }}"
                           f"QPushButton:focus {{ border: 2px solid #F0B77E; }}")
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(T.S16, T.S8, T.S8, T.S8)
        lay.setSpacing(T.S16)
        self._msg = QtWidgets.QLabel("")
        self._undo = QtWidgets.QPushButton("Undo   Ctrl+Z")
        self._undo.setCursor(Qt.PointingHandCursor)
        lay.addWidget(self._msg)
        lay.addWidget(self._undo)
        self._cb = None
        self._undo.clicked.connect(self._do_undo)
        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 6)
        shadow.setColor(T.qcolor("#3A2A1A", 0.18))
        self.setGraphicsEffect(shadow)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self._anim = QtCore.QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(DUR)
        self._anim.setEasingCurve(EASE)
        self.hide()

    def show_message(self, text: str, undo=None, ms: int = 6000) -> None:
        self._msg.setText(text)
        self._cb = undo
        self._undo.setVisible(undo is not None)
        self.adjustSize()
        par = self.parentWidget()
        x = (par.width() - self.width()) // 2
        y_end = par.height() - self.height() - T.S24
        self.raise_()
        self.show()
        self._anim.stop()
        self._anim.setStartValue(QtCore.QPoint(x, par.height()))
        self._anim.setEndValue(QtCore.QPoint(x, y_end))
        self._anim.start()
        self._timer.start(ms)

    def has_undo(self) -> bool:
        return self.isVisible() and self._cb is not None

    def _do_undo(self) -> None:
        cb, self._cb = self._cb, None
        self.dismiss()
        if cb:
            cb()

    def trigger_undo(self) -> None:
        if self.has_undo():
            self._do_undo()

    def dismiss(self) -> None:
        self._timer.stop()
        self.hide()


class CommandMenu(QtWidgets.QDialog):
    """Ctrl+K: type to find any action. Forgives typos (letters just have to appear in order)."""

    def __init__(self, parent, actions: list[tuple[str, str, object]]):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self._actions = actions
        self.setAttribute(Qt.WA_TranslucentBackground)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(T.S16, T.S16, T.S16, T.S16)
        box = card()
        outer.addWidget(box)
        shadow = QtWidgets.QGraphicsDropShadowEffect(box)
        shadow.setBlurRadius(20)
        shadow.setOffset(0, 6)
        shadow.setColor(T.qcolor("#3A2A1A", 0.16))
        box.setGraphicsEffect(shadow)
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(T.S16, T.S16, T.S16, T.S16)
        lay.setSpacing(T.S8)
        self.edit = QtWidgets.QLineEdit()
        self.edit.setAccessibleName("Search actions")
        lay.addWidget(field("Search actions", self.edit))
        self.list = QtWidgets.QListWidget()
        self.list.setFixedHeight(296)
        lay.addWidget(self.list)
        self.empty = label("Nothing matches. Try a shorter word, like \u201csave\u201d or \u201cunits\u201d.", "muted", wrap=True)
        lay.addWidget(self.empty)
        self.setFixedWidth(520)
        self.edit.textChanged.connect(self._filter)
        self.edit.returnPressed.connect(self._run)
        self.list.itemActivated.connect(lambda *_: self._run())
        self.list.itemClicked.connect(lambda *_: self._run())
        self.edit.installEventFilter(self)
        self._filter("")

    @staticmethod
    def _score(query: str, text: str) -> int | None:
        q, t = query.lower().replace(" ", ""), text.lower()
        if not q:
            return 0
        if q in t.replace(" ", ""):
            return t.replace(" ", "").index(q)
        pos, score = 0, 100
        for ch in q:
            j = t.find(ch, pos)
            if j < 0:
                return None
            score += j - pos
            pos = j + 1
        return score

    def _filter(self, text: str) -> None:
        self.list.clear()
        scored = []
        for name, hint, fn in self._actions:
            sc = self._score(text, name)
            if sc is not None:
                scored.append((sc, name, hint, fn))
        scored.sort(key=lambda x: x[0])
        for _, name, hint, fn in scored:
            it = QtWidgets.QListWidgetItem(f"{name}" + (f"     {hint}" if hint else ""))
            it.setData(Qt.UserRole, fn)
            self.list.addItem(it)
        self.list.setCurrentRow(0)
        self.list.setVisible(bool(scored))
        self.empty.setVisible(not scored)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.edit and ev.type() == QtCore.QEvent.KeyPress and ev.key() in (Qt.Key_Down, Qt.Key_Up):
            n = self.list.count()
            if n:
                step = 1 if ev.key() == Qt.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % n)
            return True
        return super().eventFilter(obj, ev)

    def _run(self) -> None:
        it = self.list.currentItem()
        if it is None:
            return
        fn = it.data(Qt.UserRole)
        self.accept()
        if fn:
            QtCore.QTimer.singleShot(0, fn)

    def open_centered(self) -> None:
        par = self.parentWidget()
        self.adjustSize()
        g = par.geometry()
        self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 96)
        self.edit.clear()
        self.show()
        self.edit.setFocus()
