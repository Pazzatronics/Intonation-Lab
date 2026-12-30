"""The three tabs under the map: Strings, Sweeten, Note detail."""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from .. import theory
from ..session import Session
from . import theme as T
from .plots import ContourPlot, OvertonePlot, signed
from .widgets import ChevronButton, PressButton, field, label

CENT = "\u00a2"


@dataclass
class ViewState:
    view: str = "relative"            # relative | absolute
    unit: str = "cents"
    sweeten: str = "off"
    zone: str = "Frets 0-5 (open position)"
    chord_set: str = ""
    chord_keys: set = dc_field(default_factory=set)
    strength: float = 0.5
    apply_saddle: bool = False
    reference: str = "et"             # et | just
    key_pc: int = 4                   # E

    def previewing(self) -> bool:
        return self.sweeten != "off" or self.reference == "just" or self.apply_saddle


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def make_table(headers: list[str], tips: list[str] | None = None) -> QtWidgets.QTableWidget:
    t = QtWidgets.QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(28)
    t.verticalHeader().setMinimumSectionSize(28)
    t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    t.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
    t.setFocusPolicy(Qt.NoFocus)
    t.setShowGrid(False)
    t.setWordWrap(False)
    hh = t.horizontalHeader()
    hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    hh.setHighlightSections(False)
    hh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
    hh.setStretchLastSection(True)
    for i, tip in enumerate(tips or []):
        if tip:
            t.horizontalHeaderItem(i).setToolTip(tip)
    return t


def put(t: QtWidgets.QTableWidget, row: int, col: int, text: str, color: str | None = None,
        bold: bool = False, tip: str = "") -> None:
    it = QtWidgets.QTableWidgetItem(text)
    it.setFont(T.font(13, 600 if bold else 400, tabular=True))
    if color:
        it.setForeground(QtGui.QColor(color))
    if tip:
        it.setToolTip(tip)
    t.setItem(row, col, it)


def tone(c: float, tol: float = 1.0) -> str:
    return T.GOOD if abs(c) <= tol else (T.SHARP if c > 0 else T.FLAT)


def sharp_flat(c: float, tol: float = 0.5) -> str:
    """'+3.2 c sharp' / '-1.4 c flat'; inside half a cent it is just the number."""
    if abs(c) < tol:
        return f"{signed(c)} {CENT}"
    return f"{signed(c)} {CENT} {'sharp' if c > 0 else 'flat'}"


# ------------------------------------------------------------------ Strings tab
class StringsPanel(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, T.S16, 0, 0)
        lay.setSpacing(T.S8)
        self.empty = label("No notes captured yet. Press Start listening, then play each highlighted note "
                           "once and let it ring. This table fills in one string at a time, and each string's "
                           "saddle advice appears once you have notes from low and high on the neck.",
                           "muted", wrap=True)
        self.table = make_table(
            ["String", "Open string", "Fretted average", "12th fret", "Furthest out", "Saddle", "Nut end",
             "Frets 1 to 3", "Scatter"],
            ["", "How far the open string is from the tuner pitch.",
             "Average error of the fretted notes against their own open string.",
             "The classic single check: 12th fret against the open string.",
             "The fretted note furthest from where it should be.",
             "Back = away from the neck (longer string). Forward = toward the neck.",
             "Sharpness shared by every fretted note on this string. Usually fretting pressure or action; "
             "the fix is nut compensation or tuning the open string that much flat.",
             "Extra sharpness on the first three frets beyond the rest of the string. More than about "
             "1 cent usually means the nut slot is high.",
             "What the nut + saddle model does not explain: individual frets and measuring noise."])
        self.note = label("Back = away from the neck (longer string), Forward = toward the neck. Estimates from a "
                          "nut + saddle model: move part of the way, retune, then measure that string again.",
                          "muted", wrap=True)
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(6, QtWidgets.QHeaderView.Stretch)       # the wordy column takes up the slack
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.empty)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.note)

    def refresh(self, s: Session, model: theory.IntonationModel) -> None:
        has = bool(s.notes) or bool(s.opens)
        self.empty.setVisible(not has)
        self.table.setVisible(has)
        self.note.setVisible(has)
        if not has:
            return
        t = self.table
        t.setRowCount(s.n_strings)
        for row in range(s.n_strings):
            st = s.n_strings - 1 - row
            rel = model.rel[st]
            put(t, row, 0, f"{s.string_number(st)}  \u00b7  {s.string_label(st)}", bold=True)
            oe = s.open_error(st)
            if oe is None:
                put(t, row, 1, "Not played yet", T.MUTED)
            else:
                drift = s.open_drift(st)
                extra = f", drifted {drift:.1f}" if drift > 1.5 else ""
                put(t, row, 1, sharp_flat(oe) + extra, tone(oe, 2.0),
                    tip="The string moved while you measured it. Each fretted note is compared with the "
                        "open readings taken before and after it, so the drift is already allowed for." if extra else "")
            for col in range(2, 9):
                put(t, row, col, "", T.MUTED)
            if rel:
                avg = sum(rel.values()) / len(rel)
                put(t, row, 2, f"{signed(avg)} {CENT}  ({len(rel)} notes)", tone(avg))
                worst = max(rel, key=lambda f: abs(rel[f]))
                put(t, row, 4, f"{signed(rel[worst])} {CENT} at fret {worst}", tone(rel[worst]))
            else:
                put(t, row, 2, "None yet", T.MUTED)
            put(t, row, 3, f"{signed(rel[12])} {CENT}" if 12 in rel else "Not measured",
                tone(rel[12]) if 12 in rel else T.MUTED)
            fit = model.fits[st]
            if not fit.ok:
                put(t, row, 5, "Needs fret 12, or 3 frets spread out", T.MUTED)
                continue
            word = "Back" if fit.saddle_mm > 0 else "Forward"
            give = f"give or take {theory.fmt_len(fit.saddle_se_mm)}"
            if abs(fit.saddle_mm) < max(0.15, fit.saddle_se_mm):
                put(t, row, 5, "Leave it", T.GOOD, bold=True,
                    tip=f"The model says {word.lower()} {theory.fmt_len(fit.saddle_mm)}, {give}. "
                        "That is too small to tell apart from measuring scatter.")
            else:
                tail = "  (12th fret only)" if fit.basis == "12th" else ""
                put(t, row, 5, f"{word} {theory.fmt_len(fit.saddle_mm)}{tail}", T.INK, bold=True,
                    tip=f"The error grows by {signed(fit.saddle_c12)} {CENT} between the nut and the 12th fret. "
                        f"The move is good to {give}, from the scatter in this string's notes.")
            if fit.basis == "fit":
                put(t, row, 6, f"{signed(fit.nut_c)} {CENT} on every fret", tone(fit.nut_c, 1.5),
                    tip=f"Same effect as {theory.fmt_len(fit.nut_mm)} of nut compensation "
                        f"({'toward the bridge' if fit.nut_mm > 0 else 'away from the bridge'}), "
                        f"or tuning the open string {abs(fit.nut_c):.1f} {CENT} {'flat' if fit.nut_c > 0 else 'sharp'}.")
                if fit.nut_excess is not None:
                    high = fit.nut_excess > 1.0
                    put(t, row, 7, f"{signed(fit.nut_excess)} {CENT}" + ("  check nut slot" if high else ""),
                        T.SHARP if high else T.MUTED)
                put(t, row, 8, f"\u00b1{fit.resid_rms:.1f} {CENT}", T.MUTED)
            else:
                put(t, row, 6, "Measure more frets", T.MUTED,
                    tip="With only the 12th fret there is no way to tell nut-end error from saddle-end error.")


# ------------------------------------------------------------------ Sweeten tab
class SweetenPanel(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, vs: ViewState, parent=None):
        super().__init__(parent)
        self.vs = vs
        self._busy = False
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(0, T.S16, 0, 0)
        root.setSpacing(T.S24)

        # ---- controls, column A: which sweetening
        col_a = QtWidgets.QVBoxLayout()
        col_a.setSpacing(T.S16)
        cyc = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(cyc)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T.S8)
        self.prev_btn = ChevronButton(-1, "Previous sweetening")
        self.next_btn = ChevronButton(1, "Next sweetening (S)")
        self.mode_name = label("Off", "status")
        self.mode_name.setAlignment(Qt.AlignCenter)
        row.addWidget(self.prev_btn)
        row.addWidget(self.mode_name, 1)
        row.addWidget(self.next_btn)
        self.mode_desc = label("", "muted", wrap=True)
        self.mode_desc.setMinimumHeight(64)
        self.mode_desc.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        col_a.addWidget(field("Sweetening  \u00b7  press S to cycle", cyc))
        col_a.addWidget(self.mode_desc)
        col_a.addStretch(1)
        wa = QtWidgets.QWidget()
        wa.setLayout(col_a)
        wa.setFixedWidth(256)
        root.addWidget(wa)

        # ---- controls, column B: options
        col_b = QtWidgets.QVBoxLayout()
        col_b.setSpacing(T.S16)
        self.zone = QtWidgets.QComboBox()
        self.zone.addItems(list(theory.ZONES))
        self.zone_field = field("Balance over", self.zone)
        col_b.addWidget(self.zone_field)
        self.chord_combo = QtWidgets.QComboBox()
        self.chord_combo.setToolTip("Pick a group, or tick your own chords in the table.")
        self.chord_field = field("Sweeten for", self.chord_combo)
        col_b.addWidget(self.chord_field)
        self.strength = QtWidgets.QSlider(Qt.Horizontal)
        self.strength.setRange(0, 100)
        self.strength.setValue(round(vs.strength * 100))
        self.strength.setAccessibleName("Sweetening strength")
        self.strength.setToolTip("0% is the straight tuner, 100% goes all the way to the purest fit for the ticked chords.")
        self.strength_lbl = label("", "field")
        sbox = QtWidgets.QWidget()
        sl = QtWidgets.QVBoxLayout(sbox)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(T.S8)
        sl.addWidget(self.strength_lbl)
        sl.addWidget(self.strength)
        self.strength_field = sbox
        col_b.addWidget(sbox)
        self.ref = QtWidgets.QComboBox()
        self.ref.addItems(["Equal temperament (tuner)", "Just intonation (pure)"])
        self.ref.setToolTip("Equal temperament is what the frets are cut to and what a tuner shows. Just intonation is "
                            "the pure, beat-free version of one key: switch to it to see how far any fretted guitar "
                            "sits from pure thirds and sixths, even with perfect intonation.")
        self.key = QtWidgets.QComboBox()
        self.key.addItems(theory.NOTE_NAMES)
        self.key.setCurrentIndex(4)
        self.key.setAccessibleName("Key for just intonation")
        self.key.setFixedWidth(64)
        refrow = QtWidgets.QWidget()
        rl = QtWidgets.QHBoxLayout(refrow)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(T.S8)
        rl.addWidget(self.ref, 1)
        rl.addWidget(self.key)
        col_b.addWidget(field("Compare the map against", refrow))
        self.saddle_chk = QtWidgets.QCheckBox("Preview my saddle moves")
        self.saddle_chk.setToolTip("Shows the map as it should look after the saddle moves on the Strings tab.")
        col_b.addWidget(self.saddle_chk)
        col_b.addStretch(1)
        wb = QtWidgets.QWidget()
        wb.setLayout(col_b)
        wb.setFixedWidth(232)
        root.addWidget(wb)

        # ---- results
        right = QtWidgets.QVBoxLayout()
        right.setSpacing(T.S8)
        self.strip_title = label("TUNE EACH OPEN STRING TO", "h2")
        right.addWidget(self.strip_title)
        self.strip = QtWidgets.QGridLayout()
        self.strip.setHorizontalSpacing(T.S16)
        self.strip.setVerticalSpacing(0)
        self._strip_lbls: list[tuple[QtWidgets.QLabel, QtWidgets.QLabel, QtWidgets.QLabel]] = []
        for i in range(6):
            a, b, c = label("", "field"), label("", "status"), label("", "muted")
            b.setFont(T.font(14, 600, tabular=True))
            c.setFont(T.font(12, 400, tabular=True))
            for r_, w in enumerate((a, b, c)):
                self.strip.addWidget(w, r_, i)
            self._strip_lbls.append((a, b, c))
        self.strip.setColumnStretch(6, 1)
        right.addLayout(self.strip)
        self.summary = label("", "body", wrap=True)
        right.addWidget(self.summary)
        self.table = make_table(
            ["Chord", "Perfect guitar", "Straight tuner", "This setting", "Change"],
            ["Tick the chords to sweeten for (Chord-tuned mode).",
             "A perfectly intonated guitar still has equal-tempered frets, so no chord is at zero.",
             "Your guitar with every open string dead on the tuner.",
             "Your guitar tuned to the offsets above.",
             "Lower is sweeter: the chord's thirds and fifths are closer to pure, beat-free intervals."])
        self.table.horizontalHeader().setToolTip("How far each chord's intervals are from pure (RMS, cents). Lower is sweeter.")
        self.table.setMinimumHeight(88)
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        right.addWidget(self.table, 1)
        self.nochords = label("Chord shapes aren't built in for this tuning, so there is no chord table and "
                              "Chord-tuned has nothing to work with. Balanced and the presets still work.",
                              "muted", wrap=True)
        right.addWidget(self.nochords)
        root.addLayout(right, 1)

        self.prev_btn.clicked.connect(lambda: self.cycle(-1))
        self.next_btn.clicked.connect(lambda: self.cycle(1))
        self.zone.currentTextChanged.connect(self._on_zone)
        self.chord_combo.currentTextChanged.connect(self._on_chord_set)
        self.strength.valueChanged.connect(self._on_strength)
        self.saddle_chk.toggled.connect(self._on_saddle)
        self.ref.currentIndexChanged.connect(self._on_ref)
        self.key.currentIndexChanged.connect(self._on_ref)
        self.table.itemChanged.connect(self._on_item)

    # ---- user input
    def cycle(self, step: int) -> None:
        keys = [m[0] for m in theory.SWEETEN_MODES]
        self.vs.sweeten = keys[(keys.index(self.vs.sweeten) + step) % len(keys)]
        self.changed.emit()

    def _on_zone(self, text: str) -> None:
        if not self._busy:
            self.vs.zone = text
            self.changed.emit()

    def _on_chord_set(self, text: str) -> None:
        if self._busy or text.startswith("Custom"):
            return
        self.vs.chord_set = text
        self.vs.chord_keys = set()          # filled from the set on refresh
        self.changed.emit()

    def _on_strength(self, v: int) -> None:
        self.strength_lbl.setText(f"Strength  \u00b7  {v}%")
        if not self._busy:
            self.vs.strength = v / 100.0
            self.changed.emit()

    def _on_saddle(self, on: bool) -> None:
        if not self._busy:
            self.vs.apply_saddle = on
            self.changed.emit()

    def _on_ref(self, *_) -> None:
        self.key.setVisible(self.ref.currentIndex() == 1)
        if not self._busy:
            self.vs.reference = "just" if self.ref.currentIndex() == 1 else "et"
            self.vs.key_pc = self.key.currentIndex()
            self.changed.emit()

    def _on_item(self, item: QtWidgets.QTableWidgetItem) -> None:
        if self._busy or item.column() != 0:
            return
        key = item.data(Qt.UserRole)
        if item.checkState() == Qt.Checked:
            self.vs.chord_keys.add(key)
        else:
            self.vs.chord_keys.discard(key)
        self.vs.chord_set = "Custom (ticked chords)"
        if self.vs.sweeten != "chords":
            self.vs.sweeten = "chords"
        self.changed.emit()

    # ---- helpers used by the main window too
    def selected_chords(self, model: theory.IntonationModel) -> list[theory.Chord]:
        vs = self.vs
        sets = model.chord_sets
        if not sets:
            return []
        if vs.chord_set not in sets and not vs.chord_set.startswith("Custom"):
            vs.chord_set = next(iter(sets))
            vs.chord_keys = set()
        if not vs.chord_keys and vs.chord_set in sets:
            vs.chord_keys = {c.key for c in sets[vs.chord_set]}
        return [c for c in model.chords if c.key in vs.chord_keys]

    def offsets(self, model: theory.IntonationModel) -> list[float]:
        vs = self.vs
        return model.offsets(vs.sweeten, theory.ZONES.get(vs.zone, (0, 5)),
                             self.selected_chords(model), vs.strength)

    # ---- display
    def refresh(self, s: Session, model: theory.IntonationModel) -> None:
        vs = self.vs
        self._busy = True
        try:
            mode = next(m for m in theory.SWEETEN_MODES if m[0] == vs.sweeten)
            self.mode_name.setText(mode[1])
            self.mode_desc.setText(mode[2])
            self.zone_field.setVisible(vs.sweeten == "balanced")
            show_ch = vs.sweeten == "chords" and bool(model.chord_sets)
            self.chord_field.setVisible(show_ch)
            self.strength_field.setVisible(show_ch)
            self.zone.setCurrentText(vs.zone)
            self.saddle_chk.setChecked(vs.apply_saddle)
            self.ref.setCurrentIndex(1 if vs.reference == "just" else 0)
            self.key.setCurrentIndex(vs.key_pc)
            self.key.setVisible(vs.reference == "just")
            chosen = self.selected_chords(model)
            names = list(model.chord_sets) + ["Custom (ticked chords)"]
            if [self.chord_combo.itemText(i) for i in range(self.chord_combo.count())] != names:
                self.chord_combo.clear()
                self.chord_combo.addItems(names)
            self.chord_combo.setCurrentText(vs.chord_set if vs.chord_set in names else names[0])
            self.strength.setValue(round(vs.strength * 100))
            self.strength_lbl.setText(f"Strength  \u00b7  {round(vs.strength * 100)}%")
            self.strip_title.setText("YOUR OPEN STRINGS AS MEASURED" if vs.sweeten == "off"
                                     else "TUNE EACH OPEN STRING TO")

            offs = self.offsets(model)
            straight = [0.0] * model.n_strings
            for i, (a, b, c) in enumerate(self._strip_lbls):
                st = model.n_strings - 1 - i if i < model.n_strings else None
                if st is None:
                    for w in (a, b, c):
                        w.setText("")
                    continue
                a.setText(f"{s.string_number(st)}  \u00b7  {s.string_label(st)}")
                if vs.sweeten == "off" and model.open_err[st] is None:
                    b.setText("not played")
                    c.setText("")
                    b.setStyleSheet(f"color: {T.MUTED};")
                else:
                    b.setText(f"{signed(offs[st])} {CENT}")
                    b.setStyleSheet(f"color: {T.INK};")
                    c.setText(f"{s.target_hz(st, 0) * 2 ** (offs[st] / 1200):,.2f} Hz")

            measured = model.measured_count()
            if measured == 0:
                self.summary.setText("No fretted notes captured yet, so the chord table below is for a perfectly "
                                     "intonated guitar. Capture notes to see your own.")
            else:
                a = model.map_rms(straight, False, vs.reference, vs.key_pc)
                b = model.map_rms(offs, vs.apply_saddle, vs.reference, vs.key_pc)
                what = "Tuned as it is now" if vs.sweeten == "off" else "This setting"
                ref = "the tuner" if vs.reference == "et" else f"just intonation in {theory.NOTE_NAMES[vs.key_pc]}"
                verdict = ""
                if vs.sweeten != "off" or vs.apply_saddle:
                    verdict = "  Closer overall." if b < a - 0.05 else ("  Further out overall." if b > a + 0.05 else "  About the same overall.")
                self.summary.setText(f"Typical error against {ref}: straight tuner {a:.1f} {CENT}  \u2192  "
                                     f"{what.lower()} {b:.1f} {CENT}.{verdict}")

            has_ch = bool(model.chords)
            self.table.setVisible(has_ch)
            self.nochords.setVisible(not has_ch)
            if has_ch:
                t = self.table
                t.setRowCount(len(model.chords))
                for row, ch in enumerate(model.chords):
                    it = QtWidgets.QTableWidgetItem(ch.name)
                    it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                    it.setCheckState(Qt.Checked if ch in chosen else Qt.Unchecked)
                    it.setData(Qt.UserRole, ch.key)
                    it.setFont(T.font(13, 600 if ch in chosen and vs.sweeten == "chords" else 400))
                    it.setToolTip("Tick to sweeten for this chord (Chord-tuned).")
                    t.setItem(row, 0, it)
                    ideal = model.chord_impurity(ch, None)
                    base = model.chord_impurity(ch, straight)
                    now = model.chord_impurity(ch, offs, vs.apply_saddle)
                    put(t, row, 1, f"{ideal:.1f} {CENT}", T.MUTED)
                    put(t, row, 2, f"{base:.1f} {CENT}")
                    put(t, row, 3, f"{now:.1f} {CENT}", bold=True)
                    d = now - base
                    if abs(d) < 0.05:
                        put(t, row, 4, "no change", T.MUTED)
                    else:
                        put(t, row, 4, f"{abs(d):.1f} {CENT} {'sweeter' if d < 0 else 'rougher'}",
                            T.GOOD if d < 0 else T.SHARP)
        finally:
            self._busy = False


# ------------------------------------------------------------------- Detail tab
class DetailPanel(QtWidgets.QWidget):
    redo = QtCore.Signal()
    clear = QtCore.Signal()

    ROWS = ["Note", "Target, measured", "Against its open string", "Against the tuner", "Acts out of place by",
            "Attack", "Steadiness", "String stiffness (B)"]

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(0, T.S16, 0, 0)
        root.setSpacing(T.S24)
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(T.S16)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(T.S16)
        grid.setVerticalSpacing(T.S8)
        self.vals: dict[str, QtWidgets.QLabel] = {}
        for i, name in enumerate(self.ROWS):
            grid.addWidget(label(name, "field"), i, 0)
            v = label("", "body")
            v.setFont(T.font(13, 500, tabular=True))
            self.vals[name] = v
            grid.addWidget(v, i, 1)
        grid.setColumnStretch(1, 1)
        left.addLayout(grid)
        btns = QtWidgets.QHBoxLayout()
        btns.setSpacing(T.S8)
        self.redo_btn = PressButton("Play this note again", "", "R")
        self.clear_btn = PressButton("Clear this note", "danger", "Del")
        btns.addWidget(self.redo_btn)
        btns.addStretch(1)
        btns.addWidget(self.clear_btn)
        left.addLayout(btns)
        left.addStretch(1)
        lw = QtWidgets.QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(416)
        root.addWidget(lw)
        mid = QtWidgets.QVBoxLayout()
        mid.setSpacing(T.S8)
        mid.addWidget(label("PITCH OVER THE LIFE OF THE NOTE", "h2"))
        self.contour = ContourPlot()
        mid.addWidget(self.contour, 1)
        root.addLayout(mid, 3)
        rt = QtWidgets.QVBoxLayout()
        rt.setSpacing(T.S8)
        rt.addWidget(label("OVERTONES AGAINST EXACT MULTIPLES", "h2"))
        self.overtones = OvertonePlot()
        rt.addWidget(self.overtones, 1)
        root.addLayout(rt, 2)
        self.redo_btn.clicked.connect(self.redo)
        self.clear_btn.clicked.connect(self.clear)

    def refresh(self, s: Session, target: tuple[int, int] | None) -> None:
        v = self.vals
        if target is None:
            for w in v.values():
                w.setText("")
            self.contour.set_data([], [])
            self.overtones.set_data([], [])
            self.clear_btn.setEnabled(False)
            return
        st, fret = target
        m = s.get(st, fret)
        where = "open" if fret == 0 else f"fret {fret}"
        v["Note"].setText(f"{theory.note_name(s.midi(st, fret))}  \u00b7  {ordinal(s.string_number(st))} string "
                          f"({s.string_label(st)}), {where}")
        tgt = s.target_hz(st, fret)
        self.clear_btn.setEnabled(m is not None)
        self.clear_btn.setToolTip("" if m is not None else "Nothing captured on this note yet.")
        if m is None:
            for k in self.ROWS[2:]:
                v[k].setText("")
            v["Target, measured"].setText(f"{tgt:,.2f} Hz, not captured yet")
            self.contour.set_data([], [])
            self.overtones.set_data([], [])
            return
        v["Target, measured"].setText(f"{tgt:,.2f} Hz, {s.hz(m):,.2f} Hz"
                                      + ("  (overtone blend)" if s.basis == "blend" else ""))
        rel, ab = s.rel_error(st, fret), s.abs_error(st, fret)
        if fret == 0:
            v["Against its open string"].setText("This is the reference")
            n_read = len(s.opens.get(st, []))
            v["Acts out of place by"].setText(f"{n_read} reading{'s' if n_read != 1 else ''}, drift "
                                              f"{s.open_drift(st):.1f} {CENT}")
        elif rel is None:
            v["Against its open string"].setText("Play the open string to get this")
            v["Acts out of place by"].setText("")
        else:
            v["Against its open string"].setText(sharp_flat(rel))
            mm = theory.convert(rel, "mm", tgt, s.scale_mm, fret)
            side = "toward the bridge" if mm > 0 else "toward the nut"
            v["Acts out of place by"].setText(f"{theory.fmt_len(mm)} {side}" if abs(mm) >= 0.005 else "Nothing measurable")
        v["Against the tuner"].setText(sharp_flat(ab) if ab is not None else "")
        v["Attack"].setText(f"{signed(m.attack)} {CENT} against the settled pitch")
        v["Steadiness"].setText(f"\u00b1{m.spread:.2f} {CENT} over {m.settled:.1f} s")
        v["String stiffness (B)"].setText("Not readable on this note" if m.inharmonicity is None
                                          else f"about {m.inharmonicity:.1e}")
        self.contour.set_data(m.contour_t, m.contour_cents)
        self.overtones.set_data(m.partial_cents, m.partial_db)
