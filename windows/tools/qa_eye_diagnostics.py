"""Exercise the in-window view with synthetic samples and no camera access."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
profile = tempfile.TemporaryDirectory()
os.environ["DRYLESS_DATA_DIR"] = profile.name
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QCoreApplication, QEvent, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import config
import ui
from main import GLOBAL_QSS

app = QApplication([])
app.setStyle("Fusion")
ui.load_bundled_fonts()
app.setStyleSheet(GLOBAL_QSS)
w = ui.DrylessApp(start_worker=False)
screen = w.monitor
checks = 0


def check(value, message):
    global checks
    assert value, message
    checks += 1


def toggle():
    QTest.keyClick(w, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    app.processEvents()


def sample(**overrides):
    s = dict(face=True, eye_state="open", eye_open=True, presence="face", eye_scores=(.83, .49),
             eye_quality="ok", mesh_hz=23.96, total=12345, no_blink=.5, measurement_valid=True,
             alert_level=-1, rate=18, rolling_rate=18)
    s.update(overrides)
    w._on_stats(s)
    app.processEvents()


def geometry():
    return tuple(item.geometry().getRect() for item in (screen._camera_host, screen.camera, screen.metrics))


try:
    w.resize(1100, 700)
    w.show()
    w.activateWindow()
    app.processEvents()
    w._set_camera_state("running")
    screen.setPreviewVisible(True)
    sample()
    check(screen._diagnostics is None and screen.tips.isVisible(), "opt-in only")
    before = geometry()
    toggle()
    diag = screen._diagnostics
    check(diag and diag.isVisible() and not screen.tips.isVisible(), "shortcut displays diagnostics")
    check(not diag.isWindow() and diag.window() is w and geometry() == before, "unchanged camera and metrics")
    check(not screen.tips._timer.isActive(), "carousel suspended")
    check(diag.cells[0][2].text() == "24 Hz" and "83%" in diag.cells[1][2].text()
          and "49%" in diag.cells[1][2].text(), "scores, rate and rounding")
    for lang in ("zh", "en"):
        config.LANGUAGE = lang
        w._on_language_changed()
        w._apply_theme("dark" if lang == "zh" else "light")
        for quality in ("ok", "no_face", "landmarks", "pose", "contrast", "crop", "unavailable"):
            sample(face=quality != "no_face", eye_quality=quality)
            check(("%" in diag.cells[1][2].text()) == (quality == "ok"), "stale scores on " + quality)
            for row in diag.cells:
                for label in row:
                    check(label.fontMetrics().horizontalAdvance(label.text()) <= label.width() + 1,
                          (lang, quality, label.text(), label.width(), label.fontMetrics().horizontalAdvance(label.text()), diag.width()))
        sample(eye_state="closed", display_eye_state="open", eye_scores=(0., 1.), mesh_hz=None)
        check(diag.cells[2][1].text() == ("闭合中" if lang == "zh" else "Closing"), "raw decision")
        check("100%" in diag.cells[1][2].text() and diag.cells[0][2].text() == "—", "endpoints")
        sample(eye_scores=None, eye_state="resting")
        check("%" not in diag.cells[1][2].text() and diag.cells[2][1].text() ==
              ("双眼已闭合" if lang == "zh" else "Eyes closed"), "no cached scores")
        sample(side_view=True, total=1)
        check(diag.cells[2][1].text() == ("侧视 · 睁眼" if lang == "zh" else "Side gaze · Open")
              and "1" in diag.cells[2][2].text(), "gaze and blink count")
        for presence in ("person", "checking", "away"):
            sample(face=False, presence=presence, eye_state="absent", eye_quality="no_face")
            label = diag.cells[2][1]
            check(label.fontMetrics().horizontalAdvance(label.text()) <= label.width()+1, label.text())
    screen.setPreviewVisible(False)
    app.processEvents()
    check(not diag.isVisible() and screen.tips.isVisible(), "hidden preview")
    screen.setPreviewVisible(True)
    app.processEvents()
    check(diag.isVisible(), "preview restored")
    w._on_nav("settings")
    app.processEvents()
    check(not diag.isVisible(), "hidden page")
    toggle()
    sample(total=70)
    w._on_nav("monitor")
    app.processEvents()
    check(diag.isVisible() and "70" in diag.cells[2][2].text(), "return with fresh data")
    toggle()
    check(not diag.isVisible() and screen.tips.isVisible(), "shortcut closes")
    toggle()
    w._set_camera_state("off")
    app.processEvents()
    check(not diag.isVisible() and screen.tips.isVisible(), "camera off")
    w._set_camera_state("running")
    sample()
    check(not diag.isVisible(), "no carry-over")
    print(f"{checks} diagnostic checks passed")
finally:
    w.close()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    profile.cleanup()
