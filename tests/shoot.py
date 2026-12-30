"""Drive the real window off-screen with the simulated guitar and save screenshots."""
import os, sys, pathlib
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from PySide6 import QtWidgets, QtCore
from intonation_lab.ui import app as A, theme as T

out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "shots")
qa = QtWidgets.QApplication([])
qa.setStyle("Fusion"); qa.setStyleSheet(T.STYLESHEET); qa.setFont(T.font(13))
w = A.MainWindow(use_settings=False)
w._timer.stop()
w.resize(1480, 980)
w.show()
qa.processEvents()

def settle(ms=340):
    t = QtCore.QElapsedTimer(); t.start()
    while t.elapsed() < ms:
        qa.processEvents(); QtCore.QThread.msleep(10)

def shot(name):
    settle()
    w.grab().save(str(out / f"{name}.png"))
    print("saved", name)

def run_until(pred, limit=200000):
    n = 0
    while not pred() and n < limit:
        w._advance(0.03); n += 1
    return n

shot("01_empty")
w.use_demo()
w.start_listening()
run_until(lambda: w.session.progress()[0] >= 7)
for _ in range(22): w._advance(0.03)          # mid-capture
w.grab().save(str(out / "02_capturing.png"))
run_until(lambda: w.session.progress()[0] >= w.session.progress()[1])
for _ in range(5): w._advance(0.03)
w.stop_listening()
w._flash = None; w._update_status()
shot("03_done_relative")
print("captured", w.session.progress(), "flash:", w.status_lbl.text())
w.set_target(1, 12); w.tabs.setCurrentIndex(3); shot("04_detail")
w.set_target(4, 12); w.tabs.setCurrentIndex(1); shot("04b_neck")
w.set_target(1, 12); w.tabs.setCurrentIndex(2); w.sweeten.cycle(1); w.sweeten.cycle(1); shot("05_sweeten_balanced")
w.sweeten.cycle(1); shot("06_sweeten_taylor")
w.sweeten.cycle(1); shot("07_sweeten_chords")
w.vs.reference = "just"; w.vs.sweeten = "straight"; w._on_sweeten_changed(); shot("08_just_reference")
w.reset_preview(); w.view_seg.set_value("relative", emit=True)
w.unit_seg.set_value("mm", emit=True); w.tabs.setCurrentIndex(0); shot("09_units_mm")
w.unit_seg.set_value("cents", emit=True)
w.cmd.open_centered(); w.cmd.edit.setText("exprt"); qa.processEvents()
w.cmd.grab().save(str(out / "10_command.png")); w.cmd.hide()
w.clear_note(); qa.processEvents()
for _ in range(20): QtCore.QThread.msleep(20); qa.processEvents()
shot("11_toast_undo")
w.resize(1180, 760); shot("12_min_size")
w.session.dirty = False
