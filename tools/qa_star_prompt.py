"""Offscreen, isolated Star prompt acceptance checks. Never opens the browser."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qa-output" / "star"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
profile = tempfile.TemporaryDirectory()
os.environ["DRYLESS_DATA_DIR"] = profile.name

from qa_visual_windows import history
history(Path(profile.name))
import config
import ui
from main import GLOBAL_QSS
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

app = QApplication([])
app.setStyle("Fusion")
app.setQuitOnLastWindowClosed(False)
ui.load_bundled_fonts()
app.setFont(ui.fnt(13))
app.setStyleSheet(GLOBAL_QSS)
results = {}

def check(title, value):
    results[title] = bool(value)
    if not value:
        raise AssertionError(title)


def settle(w):
    until = time.monotonic() + 4
    while w.stats._pending:
        if time.monotonic() > until:
            raise TimeoutError("Stats load")
        QTest.qWait(10)
    QTest.qWait(30)


def run(lang, mode, case):
    config.LANGUAGE = lang
    w = ui.DrylessApp(start_worker=False)
    try:
        w.resize(1240, 780)
        w._apply_theme(mode)
        w.show()
        w.activateWindow()
        settle(w)
        side = w.sidebar
        prompt = side._star_prompt
        label = f"{mode}-{lang}-{case}/"
        marker = Path(profile.name)/"star-prompt-seen"
        check(label+"production-times", (prompt.DWELL_MS, prompt.VISIBLE_MS) == (4000, 10000))
        real_time = case == "timeout" and "--realtime" in sys.argv
        if not real_time:
            prompt.DWELL_MS = 150
            prompt.VISIBLE_MS = 500
        check(label+"monitor-excluded", not prompt.timer.isActive())
        if case == "early":
            side._project_button.click()
        start = time.monotonic()
        w._on_nav("stats")
        settle(w)
        if case in ("repeat", "early"):
            check(label+"skip", not prompt.timer.isActive() and prompt.done and marker.exists())
            return
        check(label+"wait", prompt.timer.isActive() and not prompt.bubble)
        if case == "close":
            w.hide()
            app.processEvents()
            check(label+"background", not prompt.timer.isActive() and not marker.exists())
            w.show()
            QApplication.setActiveWindow(w)
            w._on_nav("stats")
            settle(w)
            check(label+"foreground", prompt.timer.isActive() and not marker.exists())
            w._on_nav("settings")
            check(label+"leave-early", not prompt.timer.isActive() and not marker.exists())
            w._on_nav("stats")
            settle(w)
            w._set_camera_state("error")
            check(label+"error", not prompt.timer.isActive() and not marker.exists())
            w.monitor._last_state = {"eye_open": True, "microbreak_active": True}
            side.setStatus("detected", "Time to move")
            prompt._historyReady(w.stats._request, None)
            check(label+"microbreak", not prompt.timer.isActive() and not marker.exists())
            w.monitor._last_state = {"eye_open": False}
            side.setStatus("detected", "Monitoring")
            prompt._historyReady(w.stats._request, None)
            check(label+"closed", not prompt.timer.isActive() and not marker.exists())
            w.monitor._last_state = None
            w._set_camera_state("off")
            days = w.stats._days
            today = w.stats._end
            w.stats._days = {today: [{"minutes": 19.99}]}
            prompt._historyReady(w.stats._request, None)
            check(label+"less-than-20", not prompt.timer.isActive())
            w.stats._days[today][0]["minutes"] = 20
            prompt._historyReady(w.stats._request, None)
            check(label+"exactly-20", prompt.timer.isActive())
            w.stats._days = days
        geometry = (side._project_button.geometry(), side._status_tile.geometry(), w.stats.geometry())
        if real_time:
            while prompt.bubble is None and time.monotonic() - start < 6:
                QTest.qWait(20)
            shown = time.monotonic()
            check(label+"4s", 4.0 <= shown - start < 6)
            print("Dwell in seconds", round(shown - start, 2))
        else:
            QTest.qWait(195)
        tip = prompt.bubble
        check(label+"visible", tip and tip.isVisible() and marker.exists())
        check(label+"fixed", geometry == (side._project_button.geometry(), side._status_tile.geometry(), w.stats.geometry()))
        check(label+"fits", tip.title.contentsRect().width() >= tip.title.fontMetrics().horizontalAdvance(tip.title.text())
              and all(tip.body.width() >= tip.body.fontMetrics().horizontalAdvance(line) for line in tip.body.text().splitlines()))
        check(label+"screenshot", w.grab().save(str(OUT/f"{mode}-{lang}-star.png")))
        if case == "close":
            tip.close_button.click()
        elif case == "timeout":
            if real_time:
                while prompt.bubble and time.monotonic() - shown < 12:
                    QTest.qWait(20)
                duration = time.monotonic() - shown
                check(label+"10s", 9.95 <= duration < 12)
                print("Visible in seconds", round(duration, 2))
            else:
                QTest.qWait(500)
        elif case == "open":
            QTest.mouseClick(tip, Qt.MouseButton.LeftButton)
        elif case == "alert":
            side.setStatus("alert_0", "Alert")
        check(label+"dismissed", not prompt.timer.isActive() and not prompt.bubble)
        w._on_nav("monitor")
        w._on_nav("stats")
        settle(w)
        check(label+"one-time", not prompt.timer.isActive())
    finally:
        w.close()
        w.deleteLater()
        app.processEvents()


with patch("widgets.sidebar.open_project", return_value=True) as opened, \
        patch("cv2.VideoCapture", side_effect=AssertionError("Camera forbidden")) as camera:
    marker = Path(profile.name)/"star-prompt-seen"
    for language, theme, action in (("zh","light","close"),("zh","light","repeat"),
                                   ("zh","dark","timeout"),("en","light","alert"),("en","dark","open"),
                                   ("en","dark","early")):
        if action != "repeat":
            marker.unlink(missing_ok=True)
        before = opened.call_count
        run(language, theme, action)
        check(action+"/only-on-click", opened.call_count == before + int(action in ("open", "early")))
    check("camera-blocked", not camera.called)
(OUT/"report.json").write_text(json.dumps(results, indent=2), encoding="utf8")
print(len(results), "passed")
