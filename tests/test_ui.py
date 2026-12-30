"""Drives the real window off-screen through the awkward paths: wrong note, open string
out of tune, undo, files, tunings without chord shapes, every unit and sweetening mode."""
import os, sys, pathlib, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np
from PySide6 import QtWidgets, QtCore
from intonation_lab import theory, synth, audio
from intonation_lab.ui import app as A, theme as T


def run():
    qa = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    qa.setStyle("Fusion"); qa.setStyleSheet(T.STYLESHEET); qa.setFont(T.font(13))
    w = A.MainWindow(use_settings=False)
    w._timer.stop(); w.resize(1480, 980); w.show(); qa.processEvents()

    def until(pred, limit=60000):
        n = 0
        while not pred() and n < limit:
            w._advance(0.03); n += 1
        assert pred(), "timed out"

    # ---- device list always offers Demo, and the app starts without an interface
    assert w.devices[-1] == audio.DEMO_DEVICE
    w.use_demo(); w.start_listening()
    assert w.listening and w.listen_btn.text().startswith("Stop listening")

    # ---- open string badly out of tune: warned first, kept on the second pluck
    w.demo.guitar.tuning_error[0] = 14.0
    until(lambda: w._flash is not None and "Tune it" in w._flash[0])
    assert not w.session.has(0, 0)
    print("open-string warning:", w._flash[0][:74], "...")
    w.demo.guitar.tuning_error[0] = 14.0           # the player ignores it and plucks again
    until(lambda: w.session.has(0, 0))
    assert abs(w.session.open_error(0) - 14.0) < 0.3
    assert w.target == (0, 1)

    # ---- wrong fret played: named, not captured
    real_note = w.demo.guitar.note
    w.demo.guitar.note = lambda s, f, fs, dur=1.9: real_note(s, f + 2, fs, dur)
    until(lambda: w._flash is not None and w._flash[0].startswith("Heard"))
    print("wrong note:", w._flash[0])
    assert "Heard G2, expected F2" in w._flash[0] and not w.session.has(0, 1)
    w.demo.guitar.note = real_note

    # ---- a full string, then the automatic open re-check
    until(lambda: w.target is not None and w.target[0] == 1)
    assert len(w.session.opens[0]) == 2, "open string read again at the end of the pass"
    assert w.session.open_drift(0) < 0.3, "a string kept out of tune is not nagged about again at the re-check"
    truth = [w.demo.guitar.true_relative_error(0, f) for f in w.session.plan_frets()[1:]]
    got = [w.session.rel_error(0, f) for f in w.session.plan_frets()[1:]]
    print("string 14 cents sharp, relative intonation still right to", round(max(abs(a - b) for a, b in zip(truth, got)), 3), "cents")
    assert max(abs(a - b) for a, b in zip(truth, got)) < 0.25
    assert len(w.model.rel[0]) == 10 and w.model.fits[0].ok
    assert w.strings.table.item(5, 5).text() != ""

    # ---- clear a note and undo it
    w.set_target(0, 12)
    before = w.session.rel_error(0, 12)
    w.clear_note(); assert not w.session.has(0, 12) and w.toast.has_undo()
    w.toast.trigger_undo(); assert abs(w.session.rel_error(0, 12) - before) < 1e-9

    # ---- re-playing the open string starts its readings afresh (undoable)
    w.set_target(0, 0); w.redo(); assert not w.session.has(0, 0)
    w.toast.trigger_undo(); assert len(w.session.opens[0]) == 2

    # ---- every unit, both views, every sweetening mode, both references
    for unit in theory.UNITS:
        w.unit_seg.set_value(unit, emit=True)
        assert w.fret.cells[(0, 12)].text
    print("fret 12 in each unit:", end=" ")
    for unit in theory.UNITS:
        w.unit_seg.set_value(unit, emit=True); print(w.fret.cells[(0, 12)].text, theory.UNIT_LABELS[unit], end=" | ")
    print()
    w.unit_seg.set_value("cents", emit=True)
    for _ in theory.SWEETEN_MODES:
        w.sweeten.cycle(1)
        assert w.vs.view == ("absolute" if w.vs.sweeten != "off" else w.vs.view)
        assert w.banner_row.isVisible() == (w.vs.sweeten != "off")
    w.vs.sweeten = "chords"; w._on_sweeten_changed()
    assert not w.sweeten.chord_field.isHidden() and w.sweeten.table.rowCount() == 15
    item = w.sweeten.table.item(0, 0); item.setCheckState(QtCore.Qt.Checked)
    assert "E" in w.vs.chord_keys and w.vs.chord_set.startswith("Custom")
    w.sweeten.ref.setCurrentIndex(1); assert w.vs.reference == "just" and "just intonation" in w.banner.text()
    w.sweeten.saddle_chk.setChecked(True); assert w.vs.apply_saddle
    w.view_seg.set_value("relative", emit=True)        # leaving the tuner view switches the previews off
    assert w.vs.sweeten == "off" and w.vs.reference == "et"
    w.reset_preview(); assert not w.banner_row.isVisible()

    # ---- pitch basis, reference pitch, scale length
    w.set_target(0, 12); r0 = w.session.rel_error(0, 12)
    w.basis_combo.setCurrentIndex(1); assert w.session.rel_error(0, 12) > r0
    w.basis_combo.setCurrentIndex(0)
    a0 = w.session.abs_error(0, 12); w.a4_spin.setValue(442.0)
    assert abs((w.session.abs_error(0, 12) - a0) + 1200 * np.log2(442 / 440)) < 1e-6
    w.a4_spin.setValue(440.0)
    mm0 = w.model.fits[0].saddle_mm; w.scale_combo.setCurrentText("24.75 in / 628.7 mm (Les Paul, SG)")
    assert abs(w.model.fits[0].saddle_mm / mm0 - 24.75 / 25.5) < 1e-6
    w.scale_combo.setCurrentText(A.CUSTOM_SCALE); assert w.scale_field.isVisible()
    w.scale_spin.setValue(25.5)

    # ---- save, new (undo), load, export
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "Strat test.intonation.json")
    w._save_to(path); assert not w.session.dirty and w.session.name == "Strat test"
    n_notes = len(w.session.notes)
    w.new_session(); assert not w.session.notes
    w.toast.trigger_undo(); assert len(w.session.notes) == n_notes
    w.new_session(); w.load_path(path); assert len(w.session.notes) == n_notes and w.session.name == "Strat test"
    w.session.export_csv(os.path.join(tmp, "x.csv")); assert w.map_card.grab().save(os.path.join(tmp, "x.png"), "PNG")
    w.load_path(os.path.join(tmp, "x.csv"))                 # not a session: refused politely
    assert len(w.session.notes) == n_notes

    # ---- fewer frets drops the notes above; tuning change clears with undo
    w.frets_spin.setValue(20); assert not w.session.has(0, 21) and w.fret.n_frets == 20
    w.frets_spin.setValue(22)
    w.tuning_combo.setCurrentText("DADGAD")
    assert not w.session.notes and not w.sweeten.nochords.isHidden() and w.sweeten.table.isHidden()
    assert w.note_lbl.text() == "D2"
    w.toast.trigger_undo(); assert w.session.notes and w.tuning_combo.currentText().startswith("Standard")
    w.tuning_combo.setCurrentText("Open G (D G D G B D)"); w.vs.sweeten = "chords"; w._on_sweeten_changed()
    offs = w.sweeten.offsets(w.model)
    print("Open G, chord-tuned at 50%:", [round(v, 1) for v in offs])
    assert offs[4] < -4, "the B string (major third of the open chord) comes down toward pure"
    w.reset_preview()

    # ---- a string that really moves between its two open readings is called out
    w.tuning_combo.setCurrentText("Standard (E A D G B E)"); w.toast.dismiss()
    w.start_listening() if not w.listening else None
    w.set_target(5, 0)
    until(lambda: w.session.has(5, 0))
    first = w.session.open_error(5)
    until(lambda: w.target == (5, 0) and w.session.needs_open_recheck(5))
    w.demo.guitar.tuning_error[5] += 9.0
    until(lambda: len(w.session.opens[5]) == 2)
    print("moved string:", w._flash[0][:66], "...")
    assert "has moved 9" in w._flash[0] and abs(w.session.open_drift(5) - 9.0) < 0.3 and abs(first) < 6

    # ---- tuning an open string in steps: nothing is stored until it is close
    #      (first real-hardware run: v0.1 stored the second pluck even though the player was still tuning)
    w.set_target(3, 0); w.session.clear_note(3, 0); w._open_pending.clear()
    w.demo.guitar.tuning_error[3] = 29.0          # the simulated player brings it down 29 -> 5.8 -> 1.2
    seen = []
    def third_time():
        if w._flash and "Tune it" in w._flash[0] and w._flash[0] not in seen:
            seen.append(w._flash[0])
        return w.session.has(3, 0)
    until(third_time)
    print("tuning in steps:", [m.split(".")[0] for m in seen], "-> kept at", round(w.session.open_error(3), 1), "cents")
    assert len(seen) == 2 and abs(w.session.open_error(3)) < 5.0

    # ---- capture log and optional recordings
    folder = A.diagnostics_dir()
    rows = list(__import__("csv").DictReader(open(folder / "capture log.csv", encoding="utf-8")))
    verdicts = {r["verdict"] for r in rows}
    print("capture log:", len(rows), "lines, verdicts", sorted(verdicts), "| a captured line:",
          {k: v for k, v in next(r for r in rows if r["verdict"] == "captured").items() if k in ("note", "clarity", "scatter", "wander", "decay_db", "overtones")})
    assert {"captured", "wrong note"} <= verdicts and all(r["clarity"] for r in rows if r["verdict"] == "captured")
    before_wavs = len(list(folder.glob("*.wav")))
    w.keep_chk.setChecked(True); w.set_target(2, 0); w.session.clear_note(2, 0)
    w.demo.guitar.tuning_error[2] = 1.0
    until(lambda: w.session.has(2, 0))
    wavs = sorted(folder.glob("*.wav"))
    assert len(wavs) == before_wavs + 1 and wavs[-1].stat().st_size > 60000, [p.name for p in wavs]
    print("recording kept:", wavs[-1].name, f"({wavs[-1].stat().st_size // 1024} KB)")
    w.keep_chk.setChecked(False)

    # ---- command menu finds actions through typos
    assert w.cmd._score("exprt", "Export CSV") is not None and w.cmd._score("zzz", "Export CSV") is None
    w.cmd._filter("swet"); assert w.cmd.list.count() >= 2

    # ---- capture tick is drawn, stop is clean, bad audio device reports instead of crashing
    w.check.play(); w.check._t = 1.0; w.check.grab()
    w.listen_btn._set_scale(0.96); w.listen_btn.grab(); w.listen_btn._set_scale(1.0)     # pressed look paints
    for i in range(w.tabs.count()):
        w.tabs.setCurrentIndex(i); qa.processEvents(); w.grab()
    assert w.tabs.count() == 4 and len(w.neck.series) == 6
    w.stop_listening(); assert not w.listening and w.listen_btn.text().startswith("Start listening")
    bad = audio.InputDevice(9999, "Ghost Interface", "ASIO", 2, 48000.0)
    w.dev_combo.addItem("Ghost Interface", bad); w.dev_combo.setCurrentIndex(w.dev_combo.count() - 1)
    w.start_listening(); assert not w.listening
    print("bad device message:", w.input_info.text())
    about = w.about_text()
    assert "Lesser General Public License" in about and "not for resale" in about and "Audio library:" in about
    assert any(a[0].startswith("About Intonation Lab") for a in w._actions), "About is in the Ctrl+K menu"
    w.session.dirty = False; w.close()
    print("UI TESTS PASSED")


if __name__ == "__main__":
    run()
