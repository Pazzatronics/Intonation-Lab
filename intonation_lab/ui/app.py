"""Main window: wires audio -> capture -> session -> screens."""
from __future__ import annotations

import csv
import math
import os
import pathlib
import sys
import time
import wave

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from .. import audio, capture, dsp, theory
from ..session import Measurement, Session
from . import theme as T
from .fretboard import Cell, FretboardWidget, Legend
from .panels import CENT, DetailPanel, StringsPanel, SweetenPanel, ViewState, ordinal, sharp_flat
from .plots import NeckPlot, TunerMeter, signed
from .widgets import CommandMenu, ElidedLabel, LevelBar, PressButton, Segmented, Toast, card, field, label

APP_NAME = "Pazzatronics Intonation Lab"
OPEN_TUNE_LIMIT = 5.0        # cents: "close enough" for an open string before measuring frets
KEEP_RECORDINGS = 40         # newest troubleshooting recordings kept on disk
LOG_FIELDS = ["time", "verdict", "reason", "note", "string", "fret", "expected_hz", "sample_rate", "driver",
              "peak_db", "clarity", "coarse_hz", "hz", "spread", "settled_s", "scatter", "wander", "glide",
              "decay_db", "sub2_db", "sub3_db", "sub4_db", "overtones", "early_overtones", "recording"]


def diagnostics_dir() -> pathlib.Path:
    """Next to the app when that is writable (so it is easy to find), else in the user's app data."""
    here = audio.app_root() / "diagnostics"
    try:
        here.mkdir(exist_ok=True)
        return here
    except OSError:
        alt = pathlib.Path(os.environ.get("LOCALAPPDATA", pathlib.Path.home())) / "Pazzatronics" / "IntonationLab" / "diagnostics"
        alt.mkdir(parents=True, exist_ok=True)
        return alt
TICK_MS = 33
CUSTOM_SCALE = "Custom length"


class CheckMark(QtWidgets.QWidget):
    """A tick that draws itself when a note is captured."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(24, 24)
        self._t = 0.0
        self._on = False
        self._anim = QtCore.QVariantAnimation(self)
        self._anim.setDuration(250)
        self._anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._step)

    def _step(self, v) -> None:
        self._t = float(v)
        self.update()

    def play(self) -> None:
        self._on = True
        self._anim.stop()
        self._anim.start()

    def clear(self) -> None:
        if self._on:
            self._on = False
            self.update()

    def paintEvent(self, ev) -> None:
        if not self._on:
            return
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        grow = 1.0 + 0.25 * math.sin(math.pi * self._t)          # the pulse
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(T.GOOD_TINT))
        p.drawEllipse(QtCore.QPointF(12, 12), 10 * grow, 10 * grow)
        path = QtGui.QPainterPath(QtCore.QPointF(7, 12.5))
        path.lineTo(10.5, 16)
        path.lineTo(17, 8.5)
        pen = QtGui.QPen(QtGui.QColor(T.GOOD), 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        pen.setDashPattern([path.length() * self._t / 1.75 + 0.01, 100])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


class Page(QtWidgets.QScrollArea):
    """Holds the whole window. On a big enough screen it does nothing; on a small one
    the layout keeps its minimum size and scrolls instead of squashing into itself."""

    def __init__(self, inner: QtWidgets.QWidget, name: str = "root"):
        super().__init__()
        self.setObjectName(name)
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        if name != "root":
            self.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.setWidget(inner)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self.fit()

    def fit(self) -> None:
        inner = self.widget()
        if inner is None:
            return
        need, room = inner.minimumSizeHint(), self.maximumViewportSize()
        bar = self.style().pixelMetric(QtWidgets.QStyle.PM_ScrollBarExtent)
        w_short, h_short = need.width() > room.width(), need.height() > room.height()
        w = max(need.width(), room.width() - (bar if h_short else 0))
        h = max(need.height(), room.height() - (bar if w_short else 0))
        inner.resize(w, h)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, use_settings: bool = True):
        super().__init__()
        self.session = Session()
        self.vs = ViewState()
        self.model = self.session.model()
        self.target: tuple[int, int] | None = (0, 0)
        self.engine: capture.CaptureEngine | None = None
        self.audio = audio.AudioInput()
        self.demo: audio.DemoSource | None = None
        self._demo_key = None
        self.listening = False
        self.devices: list[audio.InputDevice] = []
        self._flash: tuple[str, str, float] | None = None
        self._open_pending: dict[int, float] = {}     # string -> last out-of-tune first reading (cents)
        self._clip_ticks = 0
        self._last_state = ""
        self._settings = QtCore.QSettings("Pazzatronics", "IntonationLab") if use_settings else None
        self._loading = True

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(900, 600)             # smaller than the layout needs -> it scrolls instead of squashing
        self.resize(1480, 980)
        self._build()
        self._shortcuts()
        self._load_devices()
        self._restore_settings()
        self._loading = False
        self._apply_guitar_to_ui()
        self.set_target(0, 0)
        self.refresh()

        self._clock = QtCore.QElapsedTimer()
        self._clock.start()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._on_timer)
        self._timer.start()

    # ================================================================ building
    def _build(self) -> None:
        root = QtWidgets.QWidget()
        root.setObjectName("root")
        self.page = Page(root)
        self.setCentralWidget(self.page)
        outer = QtWidgets.QHBoxLayout(root)
        outer.setContentsMargins(T.S16, T.S16, T.S16, T.S16)
        outer.setSpacing(T.S16)
        outer.addWidget(self._build_sidebar())
        main = QtWidgets.QVBoxLayout()
        main.setSpacing(T.S16)
        main.addLayout(self._build_header())
        main.addWidget(self._build_tuner())
        main.addWidget(self._build_map(), 0)
        main.addWidget(self._build_tabs(), 1)
        outer.addLayout(main, 1)
        self.toast = Toast(self)

    def _build_sidebar(self) -> QtWidgets.QWidget:
        col = QtWidgets.QWidget()
        col.setFixedWidth(288)
        lay = QtWidgets.QVBoxLayout(col)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(T.S16)
        brand = QtWidgets.QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(label("Intonation Lab", "h1"))
        tag = label("Pazzatronics", "field")
        tag.setStyleSheet(f"color: {T.COPPER_DEEP};")
        brand.addWidget(tag)
        lay.addLayout(brand)

        # ---- input
        c_in = card()
        li = QtWidgets.QVBoxLayout(c_in)
        li.setContentsMargins(T.S16, T.S16, T.S16, T.S16)
        li.setSpacing(T.S16)
        head = QtWidgets.QHBoxLayout()
        head.addWidget(label("INPUT", "h2"))
        head.addStretch(1)
        self.rescan_btn = PressButton("Rescan devices", "text")
        self.rescan_btn.setToolTip("Look again for interfaces (after plugging one in).")
        head.addWidget(self.rescan_btn)
        li.addLayout(head)
        self.api_combo = QtWidgets.QComboBox()
        self.dev_combo = QtWidgets.QComboBox()
        self.ch_combo = QtWidgets.QComboBox()
        self.api_combo.setToolTip("ASIO talks straight to the interface. WASAPI is standard Windows audio and "
                                  "works with every sound card. Accuracy is the same on all of them.")
        self.ch_combo.setToolTip("The interface input your guitar is plugged into. Use its instrument (Hi-Z) setting.")
        li.addWidget(field("Driver type", self.api_combo))
        li.addWidget(field("Device", self.dev_combo))
        li.addWidget(field("Input channel", self.ch_combo))
        self.level = LevelBar()
        li.addWidget(self.level)
        self.input_info = label("Not listening yet.", "muted", wrap=True)
        self.input_info.setMinimumHeight(64)             # room for 4 lines, so nothing below it jumps
        self.input_info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.keep_chk = QtWidgets.QCheckBox("Keep recordings for troubleshooting")
        self.keep_chk.setToolTip("Off: only numbers are logged (diagnostics folder, capture log.csv).\n"
                                 "On: each captured or refused note is also saved there as a 1.5 second WAV, "
                                 f"newest {KEEP_RECORDINGS} only, so a problem can be looked at afterwards. "
                                 "It records whatever is on this input, so leave it off if that is a microphone.")
        li.addWidget(self.input_info)
        li.addWidget(self.keep_chk)
        lay.addWidget(c_in)

        # ---- guitar
        c_g = card()
        lg = QtWidgets.QVBoxLayout(c_g)
        lg.setContentsMargins(T.S16, T.S16, T.S16, T.S16)
        lg.setSpacing(T.S16)
        lg.addWidget(label("GUITAR", "h2"))
        self.tuning_combo = QtWidgets.QComboBox()
        self.tuning_combo.addItems(list(theory.TUNINGS))
        lg.addWidget(field("Tuning", self.tuning_combo))
        two = QtWidgets.QHBoxLayout()
        two.setSpacing(T.S16)
        self.frets_spin = QtWidgets.QSpinBox()
        self.frets_spin.setRange(12, 27)
        self.a4_spin = QtWidgets.QDoubleSpinBox()
        self.a4_spin.setRange(415.0, 466.0)
        self.a4_spin.setDecimals(1)
        self.a4_spin.setSingleStep(0.5)
        self.a4_spin.setSuffix(" Hz")
        two.addWidget(field("Frets", self.frets_spin))
        two.addWidget(field("Tuner reference, A", self.a4_spin))
        lg.addLayout(two)
        self.scale_combo = QtWidgets.QComboBox()
        self.scale_combo.addItems(list(theory.SCALE_LENGTHS_IN) + [CUSTOM_SCALE])
        lg.addWidget(field("Scale length", self.scale_combo))
        self.scale_spin = QtWidgets.QDoubleSpinBox()
        self.scale_spin.setRange(20.0, 36.0)
        self.scale_spin.setDecimals(3)
        self.scale_spin.setSingleStep(0.125)
        self.scale_spin.setSuffix(" in")
        self.scale_field = field("Custom scale length, inches (22 to 36)", self.scale_spin)
        self.scale_mm_lbl = label("", "muted")
        self.scale_field.layout().addWidget(self.scale_mm_lbl)
        lg.addWidget(self.scale_field)
        self.plan_combo = QtWidgets.QComboBox()
        self.plan_combo.addItems(list(theory.FRET_PLANS))
        self.plan_combo.setToolTip("Key frets is about 10 notes a string and enough for saddle advice. "
                                   "You can still click any fret on the map and capture it.")
        lg.addWidget(field("Frets to measure", self.plan_combo))
        self.basis_combo = QtWidgets.QComboBox()
        self.basis_combo.addItems(["Fundamental (like a strobe tuner)", "Overtone blend (closer to the ear)"])
        self.basis_combo.setToolTip("A stiff string's overtones run sharp. Fundamental reads the lowest partial only. "
                                    "Overtone blend averages partials 1 to 5 by loudness, which sits a little sharper, "
                                    "most of all high up on thick strings. Switch any time; nothing is re-recorded.")
        lg.addWidget(field("Pitch reading", self.basis_combo))
        lay.addWidget(c_g)
        lay.addStretch(1)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(col)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedWidth(288)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")

        self.rescan_btn.clicked.connect(self.rescan_devices)
        self.api_combo.currentIndexChanged.connect(self._on_api_changed)
        self.dev_combo.currentIndexChanged.connect(self._on_device_changed)
        self.ch_combo.currentIndexChanged.connect(self._on_channel_changed)
        self.tuning_combo.currentTextChanged.connect(self._on_tuning)
        self.frets_spin.valueChanged.connect(self._on_frets)
        self.a4_spin.valueChanged.connect(self._on_a4)
        self.scale_combo.currentTextChanged.connect(self._on_scale)
        self.scale_spin.valueChanged.connect(self._on_scale)
        self.plan_combo.currentTextChanged.connect(self._on_plan)
        self.basis_combo.currentIndexChanged.connect(self._on_basis)
        return scroll

    def _build_header(self) -> QtWidgets.QHBoxLayout:
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(T.S8)
        self.title_lbl = ElidedLabel("Untitled session", "h1")
        row.addWidget(self.title_lbl, 1)
        self.new_btn = PressButton("New", "text", "Ctrl+N")
        self.open_btn = PressButton("Open", "text", "Ctrl+O")
        self.save_btn = PressButton("Save", "text", "Ctrl+S")
        self.csv_btn = PressButton("Export CSV", "text", "Ctrl+E")
        self.png_btn = PressButton("Export map image", "text")
        self.cmd_btn = PressButton("Search actions", "", "Ctrl+K")
        for b, tip in ((self.new_btn, "Start a new session"), (self.open_btn, "Open a saved session"),
                       (self.save_btn, "Save this session"), (self.csv_btn, "Every captured note as a spreadsheet file"),
                       (self.png_btn, "The fretboard map as a picture"), (self.cmd_btn, "Find any action by typing")):
            b.setToolTip(tip)
            row.addWidget(b)
        self.new_btn.clicked.connect(self.new_session)
        self.open_btn.clicked.connect(self.open_session)
        self.save_btn.clicked.connect(self.save_session)
        self.csv_btn.clicked.connect(self.export_csv)
        self.png_btn.clicked.connect(self.export_image)
        self.cmd_btn.clicked.connect(self.open_command_menu)
        return row

    def _build_tuner(self) -> QtWidgets.QWidget:
        c = card()
        row = QtWidgets.QHBoxLayout(c)
        row.setContentsMargins(T.S16, T.S16, T.S16, T.S16)
        row.setSpacing(T.S24)

        tb = QtWidgets.QVBoxLayout()
        tb.setSpacing(0)
        tb.addWidget(label("NOTE TO PLAY", "h2"))
        self.note_lbl = label("E2", "bignote")
        self.where_lbl = label("", "body")
        self.hz_lbl = label("", "muted")
        self.hz_lbl.setFont(T.font(12, 400, tabular=True))
        tb.addWidget(self.note_lbl)
        tb.addWidget(self.where_lbl)
        tb.addWidget(self.hz_lbl)
        tb.addStretch(1)
        tw = QtWidgets.QWidget()
        tw.setLayout(tb)
        tw.setFixedWidth(176)
        row.addWidget(tw)

        mid = QtWidgets.QVBoxLayout()
        mid.setSpacing(T.S8)
        self.meter = TunerMeter()
        mid.addWidget(self.meter)
        st = QtWidgets.QHBoxLayout()
        st.setSpacing(T.S8)
        self.check = CheckMark()
        self.status_lbl = label("", "status", wrap=True)
        self.status_lbl.setMinimumHeight(40)
        self.status_lbl.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        st.addWidget(self.check)
        st.addWidget(self.status_lbl, 1)
        mid.addLayout(st)
        row.addLayout(mid, 1)

        rb = QtWidgets.QVBoxLayout()
        rb.setSpacing(0)
        rb.addWidget(label("LIVE", "h2"))
        self.cents_lbl = QtWidgets.QLabel("\u2013")
        self.cents_lbl.setFont(T.font(30, 600, tabular=True))
        self.live_hz_lbl = label("", "muted")
        self.live_hz_lbl.setFont(T.font(12, 400, tabular=True))
        rb.addWidget(self.cents_lbl)
        rb.addWidget(self.live_hz_lbl)
        rb.addStretch(1)
        rw = QtWidgets.QWidget()
        rw.setLayout(rb)
        rw.setFixedWidth(128)
        row.addWidget(rw)

        ab = QtWidgets.QVBoxLayout()
        ab.setSpacing(T.S8)
        self.listen_btn = PressButton("Start listening", "primary", "Space")
        ab.addWidget(self.listen_btn)
        sub = QtWidgets.QHBoxLayout()
        sub.setSpacing(T.S8)
        self.skip_btn = PressButton("Skip note", "text", "N")
        self.redo_btn = PressButton("Play it again", "text", "R")
        self.skip_btn.setToolTip("Move on to the next planned note without capturing this one.")
        self.redo_btn.setToolTip("Capture this note again. The new reading replaces the old one.")
        sub.addWidget(self.skip_btn, 1)
        sub.addWidget(self.redo_btn, 1)
        ab.addLayout(sub)
        ab.addStretch(1)
        aw = QtWidgets.QWidget()
        aw.setLayout(ab)
        aw.setFixedWidth(256)
        row.addWidget(aw)

        self.listen_btn.clicked.connect(self.toggle_listening)
        self.skip_btn.clicked.connect(self.skip)
        self.redo_btn.clicked.connect(self.redo)
        return c

    def _build_map(self) -> QtWidgets.QWidget:
        c = card()
        self.map_card = c
        lay = QtWidgets.QVBoxLayout(c)
        lay.setContentsMargins(T.S16, T.S16, T.S16, T.S16)
        lay.setSpacing(T.S16)
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(T.S16)
        self.view_seg = Segmented(
            [("relative", "Against its open string"), ("absolute", "Against the tuner")],
            {"relative": "Intonation proper: how far each fretted note is from where its fret should put it above "
                         "its own open string. How the open string is tuned does not matter here.",
             "absolute": "What a tuner would show on each note: the fret's error plus the open string's own tuning error."})
        self.unit_seg = Segmented([(u, theory.UNIT_LABELS[u]) for u in theory.UNITS], theory.UNIT_HELP)
        bar.addWidget(self.view_seg)
        bar.addWidget(self.unit_seg)
        bar.addStretch(1)
        self.legend = Legend()
        bar.addWidget(self.legend)
        lay.addLayout(bar)

        self.banner_row = QtWidgets.QWidget()
        br = QtWidgets.QHBoxLayout(self.banner_row)
        br.setContentsMargins(0, 0, 0, 0)
        br.setSpacing(T.S8)
        self.banner = label("", "banner")
        self.banner_reset = PressButton("Back to measured", "text")
        br.addWidget(self.banner, 1)
        br.addWidget(self.banner_reset)
        lay.addWidget(self.banner_row)

        self.fret = FretboardWidget()
        lay.addWidget(self.fret, 1)
        self.stats_lbl = label("", "muted", wrap=True)
        self.stats_lbl.setMinimumHeight(32)            # two lines, so the card never changes height
        self.stats_lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(self.stats_lbl)

        self.view_seg.changed.connect(self._on_view)
        self.unit_seg.changed.connect(self._on_unit)
        self.banner_reset.clicked.connect(self.reset_preview)
        self.fret.targetChanged.connect(lambda s, f: self.set_target(s, f))
        return c

    def _build_tabs(self) -> QtWidgets.QWidget:
        c = card()
        lay = QtWidgets.QVBoxLayout(c)
        lay.setContentsMargins(T.S16, T.S8, T.S16, T.S16)
        lay.setSpacing(0)
        c.setMinimumHeight(336)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self._tab_pages: list[Page] = []
        self.strings = StringsPanel()
        self.sweeten = SweetenPanel(self.vs)
        self.detail = DetailPanel()
        self.neck = NeckPlot()
        neck_box = QtWidgets.QWidget()
        nl = QtWidgets.QVBoxLayout(neck_box)
        nl.setContentsMargins(0, T.S16, 0, 0)
        nl.addWidget(self.neck)
        for name, w in (("Strings and saddles", self.strings), ("Along the neck", neck_box),
                        ("Sweeten", self.sweeten), ("Note detail", self.detail)):
            sa = Page(w, "tabpage")
            self._tab_pages.append(sa)
            self.tabs.addTab(sa, name)
        lay.addWidget(self.tabs)
        self.tabs.currentChanged.connect(lambda *_: QtCore.QTimer.singleShot(0, self._fit_pages))
        self.sweeten.changed.connect(self._on_sweeten_changed)
        self.detail.redo.connect(self.redo)
        self.detail.clear.connect(self.clear_note)
        return c

    def _shortcuts(self) -> None:
        def sc(keys: str, fn) -> None:
            s = QtGui.QShortcut(QtGui.QKeySequence(keys), self)
            s.setContext(Qt.WindowShortcut)
            s.activated.connect(fn)
        sc("Space", self.toggle_listening)
        sc("N", self.skip)
        sc("R", self.redo)
        sc("Delete", self.clear_note)
        sc("S", lambda: self.sweeten.cycle(1))
        sc("U", self.cycle_units)
        sc("V", self.toggle_view)
        sc("Ctrl+K", self.open_command_menu)
        sc("Ctrl+N", self.new_session)
        sc("Ctrl+O", self.open_session)
        sc("Ctrl+S", self.save_session)
        sc("Ctrl+Shift+S", self.save_session_as)
        sc("Ctrl+E", self.export_csv)
        sc("Ctrl+Z", lambda: self.toast.trigger_undo())
        self._actions = [
            ("Start or stop listening", "Space", self.toggle_listening),
            ("Skip this note", "N", self.skip),
            ("Play this note again", "R", self.redo),
            ("Clear this note", "Del", self.clear_note),
            ("Next sweetening", "S", lambda: self.sweeten.cycle(1)),
            ("Turn sweetening off, back to measured", "", self.reset_preview),
            ("Change units (cents, percent, Hz, mm, in)", "U", self.cycle_units),
            ("Switch view: open string or tuner", "V", self.toggle_view),
            ("Show Strings and saddles", "", lambda: self.tabs.setCurrentIndex(0)),
            ("Show Along the neck (error against fret)", "", lambda: self.tabs.setCurrentIndex(1)),
            ("Show Sweeten", "", lambda: self.tabs.setCurrentIndex(2)),
            ("Show Note detail", "", lambda: self.tabs.setCurrentIndex(3)),
            ("New session", "Ctrl+N", self.new_session),
            ("Open session", "Ctrl+O", self.open_session),
            ("Save session", "Ctrl+S", self.save_session),
            ("Save session as", "Ctrl+Shift+S", self.save_session_as),
            ("Export CSV", "Ctrl+E", self.export_csv),
            ("Export map image", "", self.export_image),
            ("Rescan audio devices", "", self.rescan_devices),
            ("Use the demo guitar (no interface)", "", self.use_demo),
            ("About Intonation Lab and its licenses", "", self.show_about),
        ]
        self.cmd = CommandMenu(self, self._actions)

    def about_text(self) -> str:
        from .. import __version__
        return (f"{APP_NAME} {__version__}\n"
                "Copyright (c) 2026 Connor Mack. MIT License with the Commons Clause: free to use, "
                "including in paid work; not for resale. The terms are in the LICENSE file.\n\n"
                "This program uses Qt (through PySide6) under the GNU Lesser General Public License "
                "version 3, with NumPy, sounddevice and PortAudio under their own licenses. "
                "THIRD-PARTY-NOTICES.txt and the licenses folder beside the app have the details.\n\n"
                f"Audio library: {audio.library_summary()}\n"
                "https://github.com/Pazzatronics/Intonation-Lab")

    def show_about(self) -> None:
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("About")
        box.setText(self.about_text())
        box.addButton("Close", QtWidgets.QMessageBox.AcceptRole)
        box.exec()

    # ================================================================= devices
    def _load_devices(self, keep: audio.InputDevice | None = None) -> None:
        self.devices = audio.list_inputs()
        pick = keep if keep in self.devices else audio.best_default(self.devices)
        self._fill_apis(pick)

    def _fill_apis(self, pick: audio.InputDevice) -> None:
        self.api_combo.blockSignals(True)
        self.api_combo.clear()
        for api in audio.api_names(self.devices):
            self.api_combo.addItem(audio.api_label(api), api)
        i = self.api_combo.findData(pick.api)
        self.api_combo.setCurrentIndex(max(0, i))
        self.api_combo.blockSignals(False)
        self._fill_devices(pick)

    def _fill_devices(self, pick: audio.InputDevice | None = None) -> None:
        api = self.api_combo.currentData()
        self.dev_combo.blockSignals(True)
        self.dev_combo.clear()
        for d in self.devices:
            if d.api == api:
                self.dev_combo.addItem(d.label, d)
        if pick is not None:
            for i in range(self.dev_combo.count()):
                if self.dev_combo.itemData(i) == pick:
                    self.dev_combo.setCurrentIndex(i)
        self.dev_combo.blockSignals(False)
        self._fill_channels()

    def _fill_channels(self, want: int = 0) -> None:
        dev = self.current_device()
        self.ch_combo.blockSignals(True)
        self.ch_combo.clear()
        for i in range(dev.channels if dev else 1):
            self.ch_combo.addItem(f"Input {i + 1}")
        self.ch_combo.setCurrentIndex(min(want, self.ch_combo.count() - 1))
        self.ch_combo.setEnabled(bool(dev) and dev.api != audio.DEMO_API)
        self.ch_combo.blockSignals(False)
        if not self.listening:
            self.input_info.setStyleSheet("")
            if dev and dev.api == audio.DEMO_API:
                self.input_info.setText("Demo: a simulated guitar with built-in intonation faults plays each note "
                                        "for you. Nothing needs to be plugged in.")
            elif dev:
                text = (f"{dev.samplerate / 1000:g} kHz, {dev.channels} input"
                        f"{'s' if dev.channels != 1 else ''}. Not listening yet.")
                if audio.ASIO_NOTE:
                    text += " " + audio.ASIO_NOTE
                elif sys.platform == "win32" and audio.sd is not None and not audio.ASIO_SOURCE \
                        and os.environ.get("INTONATION_NO_ASIO") != "1":
                    text += " ASIO is not in this copy; the asio folder beside the app says how to add it."
                self.input_info.setText(text)

    def current_device(self) -> audio.InputDevice | None:
        return self.dev_combo.currentData()

    def _on_api_changed(self, *_) -> None:
        self._fill_devices()
        self._restart_if_listening()

    def _on_device_changed(self, *_) -> None:
        self._fill_channels()
        self._restart_if_listening()

    def _on_channel_changed(self, *_) -> None:
        self._restart_if_listening()

    def _restart_if_listening(self) -> None:
        if self.listening and not self._loading:
            self.stop_listening()
            self.start_listening()

    def rescan_devices(self) -> None:
        was = self.listening
        cur = self.current_device()
        if was:
            self.stop_listening()
        audio.rescan()
        self._load_devices(cur)
        real = [d for d in self.devices if d.api != audio.DEMO_API]
        self.toast.show_message(f"Found {len({d.name for d in real})} input device"
                                f"{'s' if len({d.name for d in real}) != 1 else ''}.")
        if was:
            self.start_listening()

    def use_demo(self) -> None:
        self._fill_apis(audio.DEMO_DEVICE)
        self._restart_if_listening()

    # =============================================================== listening
    def toggle_listening(self) -> None:
        self.stop_listening() if self.listening else self.start_listening()

    def start_listening(self) -> None:
        dev = self.current_device()
        if dev is None:
            return
        try:
            if dev.api == audio.DEMO_API:
                key = (tuple(self.session.tuning), self.session.a4)
                if self.demo is None or self._demo_key != key:
                    self.demo = audio.DemoSource([self.session.target_hz(s, 0) for s in range(self.session.n_strings)])
                    self._demo_key = key
                self._demo_live = True
                fs = self.demo.fs
            else:
                self._demo_live = False
                fs = self.audio.open(dev, self.ch_combo.currentIndex(), self._on_audio_block)
        except Exception as exc:
            self.input_info.setText(str(exc))
            self.input_info.setStyleSheet(f"color: {T.SHARP};")
            self.flash("Couldn't start the input. See the note under Input for the fix.", "warn", 6.0)
            return
        self.input_info.setStyleSheet("")
        self.engine = capture.CaptureEngine(fs)
        self.listening = True
        self._open_pending.clear()
        self._apply_engine_target()
        self.listen_btn.set_label("Stop listening")
        kind = "simulated guitar" if self._demo_live else audio.api_label(dev.api).split(" (")[0]
        self.input_info.setText(f"Listening at {fs / 1000:g} kHz  \u00b7  {kind}")
        self._clock.restart()
        self._update_status()

    def stop_listening(self) -> None:
        self.audio.close()
        self.listening = False
        self.engine = None
        self._demo_live = False
        self.listen_btn.set_label("Start listening")
        self.meter.reset()
        self.fret.set_progress(0, False)
        self.cents_lbl.setText("\u2013")
        self.live_hz_lbl.setText("")
        self._fill_channels(self.ch_combo.currentIndex())
        self._update_status()

    def _on_audio_block(self, block) -> None:          # audio driver thread
        eng = self.engine
        if eng is not None:
            eng.feed(block)

    def _on_timer(self) -> None:
        dt = min(0.25, self._clock.restart() / 1000.0)
        self._advance(dt)

    def _advance(self, dt: float) -> None:
        """One screen-refresh step. Tests call this directly to run faster than real time."""
        eng = self.engine
        if self.listening and eng is not None:
            if getattr(self, "_demo_live", False) and self.demo is not None:
                eng.feed(self.demo.pump(dt, self.target, eng.state == eng.ARMED))
            got_live = False
            for ev in eng.tick():
                kind = ev[0]
                if kind == "level":
                    self._clip_ticks = 45 if eng.clip else max(0, self._clip_ticks - 1)
                    eng.clip = False
                    self.level.set_level(ev[1], eng.gate_db, self._clip_ticks > 0)
                elif kind == "live":
                    got_live = True
                    self._show_live(ev[1])
                elif kind == "state":
                    self.meter.set_progress(ev[2])
                    self.fret.set_progress(ev[2], True)
                    if ev[1] != self._last_state:
                        self._last_state = ev[1]
                        self._update_status()
                elif kind == "captured":
                    self._log_capture("captured", "")
                    self._on_captured(ev[1])
                elif kind == "rejected":
                    self._log_capture("refused", ev[1])
                    self.flash(ev[1], "warn", 3.5)
                elif kind == "wrong":
                    self._log_capture("wrong note", f"heard {ev[1]:.2f} Hz")
                    heard = theory.note_name(round(theory.hz_to_midi(ev[1], self.session.a4)))
                    want = theory.note_name(self.session.midi(*self.target)) if self.target else ""
                    self.flash(f"Heard {heard}, expected {want}. Check the string and fret, then pluck again.", "warn", 4.0)
            if not got_live:
                self.meter.set_reading(None)
                self.cents_lbl.setText("\u2013")
                self.cents_lbl.setStyleSheet(f"color: {T.MUTED};")
                self.live_hz_lbl.setText("")
        if self._flash and time.monotonic() > self._flash[2]:
            self._flash = None
            self._update_status()

    def _log_capture(self, verdict: str, reason: str) -> None:
        """One line per verdict in diagnostics/capture log.csv: the numbers every check looked at.
        With "Keep recordings" ticked, the audio behind it is saved too. Never raises."""
        eng = self.engine
        if eng is None or self.target is None:
            return
        try:
            folder = diagnostics_dir()
            ses, (s, fret) = self.session, self.target
            res, seg = eng.last_result, eng.last_segment
            eng.last_result = eng.last_segment = None          # a verdict made before analysis has neither
            dev = self.current_device()
            row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "verdict": verdict, "reason": reason,
                   "note": theory.note_name(ses.midi(s, fret)), "string": ses.string_number(s), "fret": fret,
                   "expected_hz": round(ses.target_hz(s, fret), 3), "sample_rate": int(eng.fs),
                   "driver": dev.api if dev else ""}
            if res is not None:
                row.update(res.diag)
            if self.keep_chk.isChecked() and seg is not None and len(seg):
                self._rec_no = getattr(self, "_rec_no", int(time.time()) % 100000) + 1
                name = f"{self._rec_no:06d} {row['note']} fret {fret} {verdict}.wav"
                pcm = (np.clip(seg, -1.0, 1.0) * 32767.0).astype("<i2")
                with wave.open(str(folder / name), "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(int(eng.fs))
                    wf.writeframes(pcm.tobytes())
                row["recording"] = name
                for old in sorted(folder.glob("*.wav"))[:-KEEP_RECORDINGS]:
                    old.unlink()
            log = folder / "capture log.csv"
            new = not log.exists()
            with open(log, "a", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=LOG_FIELDS, extrasaction="ignore")
                if new:
                    w.writeheader()
                w.writerow(row)
        except Exception:
            pass                                   # troubleshooting must never get in the way of measuring

    def _show_live(self, hz: float) -> None:
        if self.target is None:
            return
        tgt = self.session.target_hz(*self.target)
        c = dsp.cents(hz, tgt)
        self.meter.set_reading(c)
        if abs(c) < 99.95:
            self.cents_lbl.setText(f"{signed(c)} {CENT}")
            self.cents_lbl.setStyleSheet(f"color: {T.GOOD if abs(c) <= 2 else (T.SHARP if c > 0 else T.FLAT)};")
            self.live_hz_lbl.setText(f"{hz:,.2f} Hz")
        else:
            self.cents_lbl.setText(theory.note_name(round(theory.hz_to_midi(hz, self.session.a4))))
            self.cents_lbl.setStyleSheet(f"color: {T.MUTED};")
            self.live_hz_lbl.setText(f"{hz:,.2f} Hz")

    # ================================================================= capture
    def _on_captured(self, res: dsp.NoteResult) -> None:
        if self.target is None:
            return
        s, fret = self.target
        ses = self.session
        moved = 0.0
        if fret == 0:
            hz = res.freq_blend if ses.basis == "blend" else res.freq
            err = dsp.cents(hz, ses.target_hz(s, 0))
            first = not ses.opens.get(s)
            if not first:
                moved = err - ses.open_error(s)
            # Only the first reading of a string is held to the tuning limit. Later
            # readings are drift checks and must be taken exactly as the string is.
            # While the player is tuning, each pluck reads differently, so nothing is kept.
            # Two plucks in a row that agree mean "I'm leaving it there": that one is kept.
            if first and abs(err) > OPEN_TUNE_LIMIT:
                last = self._open_pending.get(s)
                if last is None or abs(err - last) > 3.0:
                    self._open_pending[s] = err
                    self.flash(f"Open {ses.string_label(s)} is {abs(err):.0f} {CENT} {'sharp' if err > 0 else 'flat'}. "
                               f"Tune it to within {OPEN_TUNE_LIMIT:g} {CENT} using the needle and pluck again. "
                               "To keep it where it is, pluck it again without retuning.", "warn", 8.0)
                    if getattr(self, "_demo_live", False) and self.demo is not None:
                        self.demo.guitar.tuning_error[s] *= 0.2        # the simulated player retunes
                    return
            self._open_pending.pop(s, None)
        ses.add(Measurement(s, fret, time.time(), res.freq, res.freq_blend, res.spread_cents, res.attack_cents,
                            res.peak_db, res.settled_seconds, list(res.partial_cents), list(res.partial_db),
                            res.inharmonicity, list(res.contour_t), list(res.contour_cents)))
        self.fret.pulse(s, fret)
        if fret == 0 and abs(moved) > 3.0:
            self.flash(f"Open {ses.string_label(s)} has moved {abs(moved):.0f} {CENT} since its first reading. That is "
                       "more than drift (a retune or a slipping string), so measure this string's frets again.",
                       "warn", 8.0)
            nxt = ses.next_target(s, fret)
            if nxt is not None:
                self.set_target(*nxt, refresh=False)
            self.refresh()
            return
        self.check.play()
        if fret == 0:
            msg = f"Open {ses.string_label(s)} captured: {sharp_flat(ses.open_error(s))} against the tuner."
        else:
            rel = ses.rel_error(s, fret)
            msg = (f"Captured: {sharp_flat(rel)} against its open string." if rel is not None
                   else "Captured. Play this string open to get its intonation value.")
        nxt = ses.next_target(s, fret)
        if nxt is None:
            msg += "  That was the last planned note."
            self.flash(msg, "ok", 6.0)
        else:
            self.flash(msg, "ok", 1.6)
            self.set_target(*nxt, refresh=False)
        self.refresh()

    def set_target(self, s: int, fret: int, refresh: bool = True) -> None:
        s = max(0, min(self.session.n_strings - 1, s))
        fret = max(0, min(self.session.n_frets, fret))
        self.target = (s, fret)
        self.fret.set_target(self.target)
        self._apply_engine_target()
        ses = self.session
        self.note_lbl.setText(theory.note_name(ses.midi(s, fret)))
        where = "open" if fret == 0 else f"fret {fret}"
        self.where_lbl.setText(f"{ordinal(ses.string_number(s))} string ({ses.string_label(s)}), {where}")
        self.hz_lbl.setText(f"Target {ses.target_hz(s, fret):,.2f} Hz")
        self._update_status()
        if refresh:
            self.detail.refresh(ses, self.target)
            self._refresh_neck()

    def _fit_pages(self) -> None:
        for pg in [self.page] + self._tab_pages:
            pg.fit()

    def _refresh_neck(self) -> None:
        """Error against fret for every string, in whatever view the map is showing."""
        ses, vs = self.session, self.vs
        cells = getattr(self, "_cells", {})
        series: dict[int, list[tuple[int, float]]] = {}
        for s in range(ses.n_strings):
            pts = []
            for fret in range(ses.n_frets + 1):
                c = cells.get((s, fret))
                if c is None or c.state != "measured" or c.cents is None:
                    continue
                pts.append((fret, 0.0 if (fret == 0 and vs.view == "relative") else c.cents))
            series[s] = pts
        hot = self.target[0] if self.target else 0
        fit = self.model.fits[hot]
        show_fit = vs.view == "relative" and fit.ok and fit.basis == "fit" and not vs.apply_saddle
        what = "against its open string" if vs.view == "relative" else (
            "against the tuner" if vs.reference == "et" else f"against just intonation in {theory.NOTE_NAMES[vs.key_pc]}")
        cap = f"Cents {what}. Bold: {ordinal(ses.string_number(hot))} string ({ses.string_label(hot)})."
        if show_fit:
            cap += " Dashed: its nut + saddle fit."
        self.neck.set_data(series, {s: ses.string_label(s) for s in range(ses.n_strings)}, hot, ses.n_frets,
                           (fit.nut_c, fit.saddle_c12) if show_fit else None, cap)

    def _apply_engine_target(self) -> None:
        if self.engine is not None:
            self.engine.set_target(self.session.target_hz(*self.target) if self.target else None)

    def skip(self) -> None:
        if self.target is None:
            return
        s, fret = self.target
        nxt = self.session.next_target(s, fret)
        if nxt is None or nxt == self.target:
            self.flash("Nothing left to skip to. Every planned note is captured.", "info", 3.0)
            return
        self.set_target(*nxt)

    def redo(self) -> None:
        if self.target is None:
            return
        s, fret = self.target
        if fret == 0 and self.session.opens.get(s):
            snap = self.session.snapshot()
            self.session.clear_note(s, 0)
            self.refresh()
            self.toast.show_message(f"Open {self.session.string_label(s)} readings cleared for a fresh one.",
                                    undo=lambda: self._restore(snap))
        if not self.listening:
            self.start_listening()
        else:
            self.flash("Ready. Play it once and let it ring.", "info", 2.5)

    def clear_note(self) -> None:
        if self.target is None or not self.session.has(*self.target):
            return
        snap = self.session.snapshot()
        s, fret = self.target
        self.session.clear_note(s, fret)
        self.refresh()
        what = f"open {self.session.string_label(s)}" if fret == 0 else f"{self.session.string_label(s)} string, fret {fret}"
        self.toast.show_message(f"Cleared {what}.", undo=lambda: self._restore(snap))

    def _restore(self, snap) -> None:
        self.session.restore(snap)
        self.refresh()

    # ================================================================== status
    def flash(self, text: str, kind: str = "info", seconds: float = 2.5) -> None:
        self._flash = (text, kind, time.monotonic() + seconds)
        if kind != "ok":
            self.check.clear()
        self._update_status()

    def _instruction(self) -> tuple[str, str]:
        ses = self.session
        if self.target is None:
            return "Pick a note on the map.", "info"
        s, fret = self.target
        name = theory.note_name(ses.midi(s, fret))
        nth = ordinal(ses.string_number(s))
        done, total = ses.progress()
        if not self.listening:
            if done == 0:
                return ("Press Start listening, then play each highlighted note once and let it ring. "
                        "Pluck lightly and keep the other strings muted.", "info")
            if done >= total:
                return "Every planned note is captured. Saddle advice is under Strings and saddles.", "ok"
            return "Paused. Press Start listening to carry on from the highlighted note.", "info"
        if self.engine is not None and self.engine.state == self.engine.RECORDING:
            return "Hold it. Let the note ring.", "info"
        if fret == 0:
            if ses.needs_open_recheck(s):
                return (f"Play the open {nth} string ({name}) once more. A second reading lets the app cancel "
                        "any drift while you worked up the string.", "info")
            return f"Play the open {nth} string ({name}) and let it ring.", "info"
        return f"Play the {nth} string at fret {fret} ({name}) and let it ring. Press just hard enough for a clean note.", "info"

    def _update_status(self) -> None:
        if self._flash and time.monotonic() <= self._flash[2]:
            text, kind = self._flash[0], self._flash[1]
        else:
            text, kind = self._instruction()
            self.check.clear()
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet(f"color: {dict(ok=T.GOOD, warn=T.SHARP).get(kind, T.INK)};")

    # =================================================================== views
    def _on_view(self, key: str) -> None:
        if key == "relative" and (self.vs.sweeten != "off" or self.vs.reference == "just"):
            self.vs.sweeten, self.vs.reference = "off", "et"
            self.toast.show_message("Sweetening and the just-intonation comparison are about what you hear, "
                                    "so they were turned off for this view.")
        self.vs.view = key
        self.refresh()

    def _on_unit(self, key: str) -> None:
        self.vs.unit = key
        self.refresh()

    def cycle_units(self) -> None:
        i = theory.UNITS.index(self.vs.unit)
        self.unit_seg.set_value(theory.UNITS[(i + 1) % len(theory.UNITS)], emit=True)

    def toggle_view(self) -> None:
        self.view_seg.set_value("absolute" if self.vs.view == "relative" else "relative", emit=True)

    def _on_sweeten_changed(self) -> None:
        if self.vs.sweeten != "off" or self.vs.reference == "just":
            self.vs.view = "absolute"
        self.refresh()

    def reset_preview(self) -> None:
        self.vs.sweeten, self.vs.reference, self.vs.apply_saddle = "off", "et", False
        self.refresh()

    # ----------------------------------------------------------------- refresh
    def _cell_value(self, model: theory.IntonationModel, s: int, fret: int, offs: list[float]) -> float | None:
        ses, vs = self.session, self.vs
        fit = model.fits[s]
        saddle = fit.saddle_c12 * theory.g(fret) if (vs.apply_saddle and fit.ok and fret > 0) else 0.0
        if vs.view == "relative":
            if fret == 0:
                return ses.open_error(s)
            rel = ses.rel_error(s, fret)
            return None if rel is None else rel - saddle
        if vs.sweeten == "off":
            v = ses.abs_error(s, fret)
            v = None if v is None else v - saddle
        elif fret == 0:
            v = offs[s]
        else:
            rel = ses.rel_error(s, fret)
            v = None if rel is None else offs[s] + rel - saddle
        if v is None:
            return None
        return v - theory.reference_offset(ses.midi(s, fret), vs.reference, vs.key_pc)

    def refresh(self) -> None:
        ses, vs = self.session, self.vs
        self.model = model = ses.model()
        offs = self.sweeten.offsets(model)
        plan = set(ses.plan_frets())
        cells: dict[tuple[int, int], Cell] = {}
        fretted: list[tuple[float, int, int]] = []
        for s in range(ses.n_strings):
            for fret in range(ses.n_frets + 1):
                name = theory.note_name(ses.midi(s, fret))
                tgt = ses.target_hz(s, fret)
                where = "open" if fret == 0 else f"fret {fret}"
                tip = f"{name}  \u00b7  {ordinal(ses.string_number(s))} string ({ses.string_label(s)}), {where}\nTarget {tgt:,.2f} Hz"
                cell = Cell()
                m = ses.get(s, fret)
                if m is None:
                    cell.state = "pending" if fret in plan else "idle"
                    tip += "\nNot captured yet. Click to make it the note to play."
                else:
                    v = self._cell_value(model, s, fret, offs)
                    if v is None:
                        cell.state = "needs_open"
                        tip += "\nCaptured, but this string's open note has not been played yet."
                    else:
                        cell.state, cell.cents = "measured", v
                        if fret == 0 and vs.unit in ("mm", "in"):
                            cell.text = theory.format_value(v, "cents") + CENT
                        else:
                            cell.text = theory.format_value(theory.convert(v, vs.unit, tgt, ses.scale_mm, fret), vs.unit)
                        if fret > 0:
                            fretted.append((v, s, fret))
                    tip += f"\nMeasured {ses.hz(m):,.2f} Hz"
                    rel, ab = ses.rel_error(s, fret), ses.abs_error(s, fret)
                    if fret > 0 and rel is not None:
                        tip += f"\n{sharp_flat(rel)} against its open string"
                    if ab is not None:
                        tip += f"\n{sharp_flat(ab)} against the tuner"
                cell.tip = tip
                cells[(s, fret)] = cell
        # colour range: wide enough for nearly all notes, so one wild note doesn't wash the map out
        mags = sorted(abs(v) for v, _, _ in fretted)
        typical = mags[min(len(mags) - 1, int(0.9 * len(mags)))] if mags else 0.0
        scale = next((x for x in (5.0, 10.0, 20.0, 40.0) if typical <= x), 80.0)
        self.fret.configure(ses.n_strings, ses.n_frets,
                            [(ses.string_number(s), ses.string_label(s)) for s in range(ses.n_strings)])
        self.fret.set_cells(cells, scale)
        self.legend.set_scale(scale)

        self.view_seg.set_value(vs.view, animate=True)
        self.unit_seg.set_value(vs.unit, animate=True)

        # banner
        parts = []
        if vs.sweeten != "off":
            parts.append("tuned with \u201c" + next(m[1] for m in theory.SWEETEN_MODES if m[0] == vs.sweeten) + "\u201d")
        if vs.apply_saddle:
            parts.append("suggested saddle moves made")
        if vs.reference == "just":
            parts.append(f"compared with just intonation in {theory.NOTE_NAMES[vs.key_pc]}")
        self.banner_row.setVisible(bool(parts))
        self.banner.setText("Preview, not a measurement:  " + "  \u00b7  ".join(parts))

        # stats
        done, total = ses.progress()
        prog = f"{done} of {total} planned notes captured.  "
        if fretted:
            avg = sum(v for v, _, _ in fretted) / len(fretted)
            wv, ws, wf = max(fretted, key=lambda x: abs(x[0]))
            what = "against its open string" if vs.view == "relative" else (
                "against the tuner" if vs.reference == "et" else f"against just intonation in {theory.NOTE_NAMES[vs.key_pc]}")
            note = ""
            if vs.view == "relative":
                note = "  The outlined Open column is each string's own tuning, not part of the average."
            self.stats_lbl.setText(f"{prog}{len(fretted)} fretted notes {what}: average {signed(avg)} {CENT}, furthest out "
                                   f"{signed(wv)} {CENT} on the {ordinal(ses.string_number(ws))} string "
                                   f"({ses.string_label(ws)}) at fret {wf}.{note}")
        elif ses.opens or ses.notes:
            self.stats_lbl.setText(prog + "Fretted notes appear on the map as you play them.")
        else:
            self.stats_lbl.setText("Nothing captured yet. Shaded cells are the planned notes; the outlined cell is the "
                                   "note to play next. Click any cell to jump to it.")

        self.strings.refresh(ses, model)
        self.sweeten.refresh(ses, model)
        self.detail.refresh(ses, self.target)
        self._cells = cells
        self._refresh_neck()
        QtCore.QTimer.singleShot(0, self._fit_pages)
        self.title_lbl.set_full_text(ses.name + ("  \u00b7  unsaved changes" if ses.dirty and (ses.notes or ses.opens) else ""))
        self.setWindowTitle(f"{ses.name} \u2013 {APP_NAME}")
        self._update_status()

    # =========================================================== guitar set-up
    def _apply_guitar_to_ui(self) -> None:
        ses = self.session
        self._loading = True
        if ses.tuning_name in theory.TUNINGS:
            self.tuning_combo.setCurrentText(ses.tuning_name)
        self.frets_spin.setValue(ses.n_frets)
        self.a4_spin.setValue(ses.a4)
        inches = ses.scale_mm / 25.4
        match = next((k for k, v in theory.SCALE_LENGTHS_IN.items() if abs(v - inches) < 1e-3), CUSTOM_SCALE)
        self.scale_combo.setCurrentText(match)
        self.scale_spin.setValue(inches)
        self.scale_field.setVisible(match == CUSTOM_SCALE)
        self.scale_mm_lbl.setText(f"= {ses.scale_mm:.1f} mm")
        self.plan_combo.setCurrentText(ses.plan)
        self.basis_combo.setCurrentIndex(1 if ses.basis == "blend" else 0)
        self._loading = False

    def _on_tuning(self, name: str) -> None:
        if self._loading or name not in theory.TUNINGS:
            return
        ses = self.session
        old = (ses.tuning_name, list(ses.tuning), ses.snapshot())
        had = bool(ses.notes or ses.opens)
        ses.tuning_name, ses.tuning = name, list(theory.TUNINGS[name])
        if had:
            ses.clear_all()

            def undo():
                ses.tuning_name, ses.tuning = old[0], old[1]
                ses.restore(old[2])
                self._apply_guitar_to_ui()
                self.set_target(0, 0)
                self.refresh()
            self.toast.show_message("Tuning changed, so the captured notes were cleared.", undo=undo)
        self.vs.chord_keys, self.vs.chord_set = set(), ""
        self.demo = None
        if self.listening and getattr(self, "_demo_live", False):
            self.stop_listening()
            self.start_listening()
        self.set_target(0, 0)
        self.refresh()

    def _on_frets(self, n: int) -> None:
        if self._loading:
            return
        ses = self.session
        ses.n_frets = n
        for key in [k for k in ses.notes if k[1] > n]:
            del ses.notes[key]
        if self.target and self.target[1] > n:
            self.set_target(self.target[0], n)
        self.refresh()

    def _on_a4(self, v: float) -> None:
        if self._loading:
            return
        self.session.a4 = float(v)
        if self.target:
            self.set_target(*self.target)
        self.refresh()

    def _on_scale(self, *_) -> None:
        if self._loading:
            return
        name = self.scale_combo.currentText()
        custom = name == CUSTOM_SCALE
        self.scale_field.setVisible(custom)
        inches = self.scale_spin.value() if custom else theory.SCALE_LENGTHS_IN[name]
        self.session.scale_mm = inches * 25.4
        self.scale_mm_lbl.setText(f"= {self.session.scale_mm:.1f} mm")
        self.refresh()

    def _on_plan(self, name: str) -> None:
        if self._loading or name not in theory.FRET_PLANS:
            return
        self.session.plan = name
        self.refresh()

    def _on_basis(self, i: int) -> None:
        if self._loading:
            return
        self.session.basis = "blend" if i == 1 else "fundamental"
        self.refresh()

    # ================================================================== files
    def new_session(self) -> None:
        ses = self.session
        if not (ses.notes or ses.opens):
            self.toast.show_message("Already a fresh session.")
            return
        snap, name, path = ses.snapshot(), ses.name, ses.path
        ses.clear_all()
        ses.name, ses.path, ses.dirty = "Untitled session", None, False
        self.set_target(0, 0)
        self.refresh()

        def undo():
            ses.restore(snap)
            ses.name, ses.path = name, path
            self.refresh()
        self.toast.show_message("Started a new session.", undo=undo, ms=9000)

    def open_session(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open session", self._last_dir(),
                                                        "Intonation Lab session (*.intonation.json *.json)")
        if path:
            self.load_path(path)

    def load_path(self, path: str) -> None:
        try:
            ses = Session.load(path)
        except Exception as exc:
            self.toast.show_message(f"Couldn't open that file. {exc}")
            return
        was = self.listening
        if was:
            self.stop_listening()
        self.session = ses
        ses.name = os.path.basename(path).replace(".intonation.json", "").replace(".json", "")
        self.vs.chord_keys, self.vs.chord_set = set(), ""
        self.demo = None
        self._apply_guitar_to_ui()
        nxt = ses.next_target(0, -1) or (0, 0)
        self.set_target(*nxt)
        self.refresh()
        self._remember_dir(path)
        self.toast.show_message(f"Opened {ses.name}.")

    def save_session(self) -> None:
        if self.session.path:
            self._save_to(self.session.path)
        else:
            self.save_session_as()

    def save_session_as(self) -> None:
        start = os.path.join(self._last_dir(), time.strftime("Intonation %Y-%m-%d") + ".intonation.json")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save session", start,
                                                        "Intonation Lab session (*.intonation.json)")
        if path:
            if not path.endswith(".json"):
                path += ".intonation.json"
            self._save_to(path)

    def _save_to(self, path: str) -> None:
        try:
            self.session.name = os.path.basename(path).replace(".intonation.json", "").replace(".json", "")
            self.session.save(path)
        except OSError as exc:
            self.toast.show_message(f"Couldn't save there. {exc.strerror or exc}. Pick another folder.")
            return
        self._remember_dir(path)
        self.refresh()
        self.toast.show_message(f"Saved {os.path.basename(path)}.")

    def export_csv(self) -> None:
        if not (self.session.notes or self.session.opens):
            self.toast.show_message("Nothing to export yet. Capture some notes first.")
            return
        start = os.path.join(self._last_dir(), self.session.name + ".csv")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export CSV", start, "CSV (*.csv)")
        if not path:
            return
        try:
            self.session.export_csv(path)
        except OSError as exc:
            self.toast.show_message(f"Couldn't write the CSV. {exc.strerror or exc}. Pick another folder.")
            return
        self._remember_dir(path)
        self.toast.show_message(f"Exported {os.path.basename(path)}.")

    def export_image(self) -> None:
        start = os.path.join(self._last_dir(), self.session.name + " map.png")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export map image", start, "PNG image (*.png)")
        if not path:
            return
        if not self.map_card.grab().save(path, "PNG"):
            self.toast.show_message("Couldn't write the image. Pick another folder.")
            return
        self._remember_dir(path)
        self.toast.show_message(f"Exported {os.path.basename(path)}.")

    def open_command_menu(self) -> None:
        self.cmd.open_centered()

    # =============================================================== settings
    def _last_dir(self) -> str:
        d = self._settings.value("last_dir", "") if self._settings else ""
        return d if d and os.path.isdir(d) else os.path.expanduser("~")

    def _remember_dir(self, path: str) -> None:
        if self._settings:
            self._settings.setValue("last_dir", os.path.dirname(path))

    def _restore_settings(self) -> None:
        st = self._settings
        if st is None:
            return
        ses = self.session
        name = st.value("tuning", ses.tuning_name)
        if name in theory.TUNINGS:
            ses.tuning_name, ses.tuning = name, list(theory.TUNINGS[name])
        try:
            ses.n_frets = int(st.value("frets", ses.n_frets))
            ses.scale_mm = float(st.value("scale_mm", ses.scale_mm))
            ses.a4 = float(st.value("a4", ses.a4))
        except (TypeError, ValueError):
            pass
        plan = st.value("plan", ses.plan)
        ses.plan = plan if plan in theory.FRET_PLANS else ses.plan
        ses.basis = "blend" if st.value("basis", "fundamental") == "blend" else "fundamental"
        unit = st.value("unit", "cents")
        self.vs.unit = unit if unit in theory.UNITS else "cents"
        self.keep_chk.setChecked(str(st.value("keep_recordings", "false")).lower() == "true")
        api, dev_name = st.value("api", ""), st.value("device", "")
        for d in self.devices:
            if d.api == api and d.name == dev_name:
                self._fill_apis(d)
                try:
                    self._fill_channels(int(st.value("channel", 0)))
                except (TypeError, ValueError):
                    pass
                break
        geo = st.value("geometry")
        if geo:
            self.restoreGeometry(geo)

    def _save_settings(self) -> None:
        st = self._settings
        if st is None:
            return
        ses, dev = self.session, self.current_device()
        for k, v in (("tuning", ses.tuning_name), ("frets", ses.n_frets), ("scale_mm", ses.scale_mm), ("a4", ses.a4),
                     ("plan", ses.plan), ("basis", ses.basis), ("unit", self.vs.unit),
                     ("keep_recordings", "true" if self.keep_chk.isChecked() else "false"),
                     ("api", dev.api if dev else ""), ("device", dev.name if dev else ""),
                     ("channel", self.ch_combo.currentIndex()), ("geometry", self.saveGeometry())):
            st.setValue(k, v)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        if hasattr(self, "toast"):
            self.toast.dismiss()

    def closeEvent(self, ev) -> None:
        if self.session.dirty and (self.session.notes or self.session.opens) and self._settings is not None:
            box = QtWidgets.QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText("This session has captured notes that aren't saved.")
            save = box.addButton("Save session", QtWidgets.QMessageBox.AcceptRole)
            box.addButton("Close without saving", QtWidgets.QMessageBox.DestructiveRole)
            keep = box.addButton("Keep working", QtWidgets.QMessageBox.RejectRole)
            box.setDefaultButton(save)
            box.exec()
            if box.clickedButton() is keep:
                ev.ignore()
                return
            if box.clickedButton() is save:
                self.save_session()
                if self.session.dirty:
                    ev.ignore()
                    return
        self.stop_listening()
        self._save_settings()
        super().closeEvent(ev)


def run(argv: list[str]) -> int:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(T.STYLESHEET)
    app.setFont(T.font(13))
    win = MainWindow()
    if "--demo" in argv or "--smoke" in argv:
        win.use_demo()
    win.show()
    for a in argv[1:]:
        if a.endswith(".json") and os.path.isfile(a):
            win.load_path(a)
    if "--smoke" in argv:                            # build check: the window came up, close it again
        print(f"Window opened: {win.width()} x {win.height()}, driver types offered: "
              f"{[win.api_combo.itemText(i) for i in range(win.api_combo.count())]}")
        QtCore.QTimer.singleShot(3000, app.quit)
    return app.exec()
