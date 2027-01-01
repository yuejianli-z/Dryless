"""Offline visual regression of Dryless' real PyQt screens.

Run python tools/qa_visual_windows.py in the Windows environment. No webcam,
user settings, or private history are read. Override QT_SCALE_FACTOR before
launch to repeat at another DPI. Output is under qa-output/visual.
"""
import argparse
from datetime import date, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qa-output" / "visual"
PORTRAIT = "readme-demo-person-16x9-crop.jpg"
EXPECTED_HASH = "9f61d2951bf4aa05647a988550bb3ffe19e7e083c65c1bcd727244c0699435a9"
SIZES = [(1240, 780), (1100, 700)]


def portrait(path):
    """Only the approved public demo portrait may enter a test screenshot."""
    from PyQt6.QtGui import QImage
    import cv2
    import numpy as np
    from blink_detector import BlinkDetector
    from capture_policy import limit_opencv_threads

    src = path or ROOT.parent / "docs" / "readme-assets" / "shared" / PORTRAIT
    if not src.is_file():
        raise FileNotFoundError(f"Provide --portrait with the public fixture {PORTRAIT}")
    content = src.read_bytes()
    if hashlib.sha256(content).hexdigest() != EXPECTED_HASH:
        raise ValueError("Unrecognized public portrait. No screenshot taken.")
    limit_opencv_threads()
    original = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
    detector = BlinkDetector()
    try:
        for i in range(10):
            frame = detector.process_frame(original.copy(), now=20 + i / 15, draw=True)[0]
        if not (detector.face_detected and detector.measurement_valid
                and np.any(frame != original)):
            raise ValueError("Failed to detect the public portrait and draw eye landmarks")
        return QImage(frame.data, frame.shape[1], frame.shape[0], frame.strides[0],
                      QImage.Format.Format_BGR888).copy()
    finally:
        detector.release()


def history(folder):
    days = {}
    for i in range(30):
        if i in (3, 9, 10):
            continue
        days[(date.today() - timedelta(days=i)).isoformat()] = [
            {"minute": m, "time": f"{9 + m // 60:02}:{m % 60:02}",
             "blinks": max(0, round(15 + 7 * math.sin(i / 4) + m % 3))}
            for m in range(25 + i * 4)]
    (folder / "blink_data.json").write_text(json.dumps({"days": days}), encoding="utf8")


def luminance(color):
    from PyQt6.QtGui import QColor
    def linear(c):
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
    q = QColor(color)
    if not q.isValid() or q.alpha() != 255:
        raise ValueError(f"Contrast requires an opaque color, got {color!r}")
    return sum(a * linear(b) for a, b in zip((.2126, .7152, .0722), q.getRgbF()))


def controls(window, section):
    """Only fixed controls should preserve rectangles. Text alone may reflow."""
    side, top = window.sidebar, window.titlebar
    items = {"camera": top._camera_btn, "sound": window.monitor._sound_button,
             "language": top._lang_btn, "project": side._project_button,
             **{"nav-" + key: btn for key, btn in side._buttons.items()}}
    on_monitor = section in ("monitor", "lost", "alert", "hidden", "off", "missing",
                             "denied", "no-frame", "disconnected", "open")
    if on_monitor or section == "stats":
        panel = (window.stats if section == "stats" else window.monitor).rhythm
        items.update(rhythm=panel.trend, window_length=panel.picker,
                     **{f"window-{minutes or 'auto'}": button for minutes, button in panel.buttons.items()})
    if on_monitor:
        m = window.monitor
        items.update(preview=m._preview_button, pause=m._pause_button,
                     camera_frame=m._camera_stack, metrics=m.metrics, more=m._stats_button)
    elif section == "stats":
        s = window.stats
        items.update(export=s._export_button, grain=s._grain_combo, chart=s._chart,
                     **{"range-" + k: v for k, v in s._range_buttons.items()})
    else:
        s = window.settings
        items.update({f"tab{i}": b for i, b in enumerate(s._tabs)})
        if section == "settings0":
            items.update(wait=s._wait, interval=s._interval, play=s._preview_button,
                         **{"sound-" + k: v for k, v in s._theme_buttons.items()})
        elif section == "settings3":
            p = s.preferences
            items.update(p.switches, clear=p.clear, **{f"retention-{i}": b for i, b in enumerate(p.days)},
                         **{f"camera-{i}": b for i, b in enumerate(p.camera)})
        elif section == "settings1":
            for name, group in (("resolution", s._res_buttons), ("lang", s._lang_buttons),
                                ("appearance", s._appearance_buttons)):
                items.update({f"{name}-{k}": v for k, v in group.items()})
        else:
            items.update(threshold=s._sensitivity, duration=s._closed_frames if section == 'frames' else s._min_closed,
                         frames=s._frames, mode_time=s._closure_modes[0], mode_count=s._closure_modes[1])
    return items


def run(app, fixture, report):
    import config
    import history_store
    import theme as T
    import ui
    from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, Qt
    from PyQt6.QtWidgets import QComboBox, QLabel, QPushButton, QWidget
    from PyQt6.QtTest import QTest

    frames = {}
    def check(name, passed, details=None):
        row = {"name": name, "pass": bool(passed)}
        if details is not None:
            row["detail"] = details
        report["checks"].append(row)

    def colors(mode):
        checks = [
            ("C_TEXT", "C_CARD", 4.5), ("C_TEXT2", "C_CARD", 4.5),
            ("C_TEXT", "C_BG", 4.5), ("C_TEXT2", "C_BG", 4.5),
            ("S_TEXT", "S_ACTIVE", 4.5), ("S_TEXT_DIM", "S_BG", 4.5),
            ("BRAND_MID", "BRAND_SOFT", 4.5), ("TOOL_GLYPH", "C_CARD", 3),
            ("TOOL_GLYPH", "C_TITLEBAR", 3), ("ICON_FG", "ICON_BG", 3),
            ("C_TEXT3", "C_CARD", 4.5), ("C_TEXT3", "C_SURFACE", 4.5),
        ]
        status = {name: getattr(T, name) for name in ("SUCCESS", "WARN", "DANGER", "WAITING")}
        status.update({f"ALERT_{i}": level["c"] for i, level in enumerate(T.ALERT_LEVELS)})
        checks.extend((fg, bg, 4.5) for fg in status for bg in ("S_BG", "C_CARD"))
        for fg, bg, minimum in checks:
            ink = status[fg] if fg in status else getattr(T, fg)
            paper = getattr(T, bg)
            lo, hi = sorted((luminance(ink), luminance(paper)))
            ratio = (hi + .05) / (lo + .05)
            check(f"{mode}/contrast/{fg}-{bg}", ratio >= minimum,
                  {"ratio": round(ratio, 3), "minimum": minimum, "colors": [ink, paper]})

    def settle():
        app.processEvents()
        deadline = time.monotonic() + 5
        while w.stats._pending is not None:
            if time.monotonic() > deadline:
                raise TimeoutError("Statistics did not settle in five seconds")
            QTest.qWait(10)
        QTest.qWait(40)
        app.processEvents()

    def rect(widget):
        return widget.rect().translated(widget.mapTo(w, QPoint(0, 0)))

    def capture(section, suffix=""):
        settle()
        key = f"{mode}-{lang}-{section}{suffix}" + ("-1100" if width == 1100 else "")
        pix = w.grab()
        if not pix.save(str(OUT / f"{key}.png")):
            raise OSError("Cannot write screenshot " + key)
        report["screens"][key] = [pix.width(), pix.height()]
        check(key + "/window", (w.width(), w.height()) == (width, height))
        widgets = controls(w, section)
        bounds = {k: rect(v).getRect() for k, v in widgets.items()}
        report["geometry"][key] = bounds
        missing = [k for k, v in widgets.items() if not v.isVisible() or v.rect().isEmpty()]
        check(key + "/visible", not missing, missing)
        reference = (mode, width, section, suffix)
        if lang == "zh":
            frames[reference] = bounds
        else:
            old = frames[reference]
            moved = {k: (old.get(k), bounds.get(k)) for k in sorted(old.keys() | bounds.keys())
                     if old.get(k) != bounds.get(k)}
            check(key + "/zh-en-stable", not moved, moved)
        if section in ("monitor", "lost", "alert"):
            ratio = w.monitor.camera.width() / max(1, w.monitor.camera.height())
            check(key + "/frame", w.monitor.camera._frame is not None
                  and abs(ratio - fixture.width() / fixture.height()) < .01)
        elif section in ("off", "hidden", "missing", "denied", "no-frame", "disconnected", "open"):
            if section not in ("off", "hidden"):
                check(key + "/error", w.monitor._preview_button.isEnabled() and
                      w.monitor._preview_button.text() == ("重试" if lang == "zh" else "Retry")
                      and w.monitor._status_key == "error" and "camera:" not in w.monitor._message_body.text())
            check(key + "/private", w.monitor._preview_hidden_title.isVisible()
                  and not w.monitor.camera.isVisible() and w.monitor.camera._frame is None)
        elif section == "stats":
            check(key + "/history", bool(w.stats._days) and not w.stats._load_error)
        outside, clipped = [], []
        wrapped = []
        for widget in w.findChildren(QWidget):
            if not widget.isVisible() or widget.window() != w:
                continue
            if not isinstance(widget, (QLabel, QPushButton, QComboBox)):
                continue
            label = widget.currentText() if isinstance(widget, QComboBox) else widget.text()
            bounds_on_window = rect(widget)
            if not w.rect().contains(bounds_on_window):
                outside.append([label, bounds_on_window.getRect()])
            # Fixed controls are tested against their Qt text metrics, not
            # against sizeHint() which can include optional style padding.
            if not label:
                continue
            if isinstance(widget, QLabel) and widget.wordWrap():
                needed = widget.heightForWidth(widget.width())
                if needed > widget.height() + 1:
                    wrapped.append([label, needed, widget.height()])
                continue
            if "\n" in label:
                continue
            if isinstance(widget, QLabel) and label.startswith("<"):
                continue  # Rich-text wordmark is inspected in the screenshot.
            available = widget.contentsRect().width()
            if isinstance(widget, QPushButton) and not widget.icon().isNull():
                available -= widget.iconSize().width() + 4
            if isinstance(widget, QComboBox):
                available -= 16  # reserve room for the disclosure arrow
            if isinstance(widget, QPushButton):
                label = label.replace("&&", "&")
            needed = widget.fontMetrics().horizontalAdvance(label)
            if needed > available + 1:
                clipped.append([label, needed, available])
        check(key + "/inside-window", not outside, outside)
        check(key + "/single-line-text", not clipped, clipped)
        check(key + "/wrap-height", not wrapped, wrapped)

    def popup(name, menu):
        settle()
        key = f"{mode}-{lang}-{name}"
        check(key + "/visible", menu.isVisible())
        pix = menu.grab()
        if not pix.save(str(OUT / f"{key}.png")):
            raise OSError("Cannot write menu " + key)
        report["screens"][key] = [pix.width(), pix.height()]
        padding = 60 if menu.parentWidget().property("centerMenuText") else 42
        clipped = [a.text() for a in menu.actions() if not a.isSeparator() and
                   menu.fontMetrics().horizontalAdvance(a.text()) + padding
                   + (0 if a.icon().isNull() else 24) > menu.actionGeometry(a).width()]
        check(key + "/fits", not clipped, clipped)
        QTest.keyClick(menu, Qt.Key.Key_Escape)
        settle()
        check(key + "/dismissed", not menu.isVisible() and config.LANGUAGE == lang)

    def session(count):
        # Keep the same 09:00 origin as the synthetic history, independent
        # of the local clock. Exercise gaps, true zero and fractional rates.
        blinks = [12, 18, 16, 20, 19, 14, 18, 17, 22, 18, 16, 0, 20, 0, 15]
        seconds = [60] * 11 + [0, 60, 60, 60]
        for i in range(15, count):
            seconds.append(0 if i in (32, 33, 51) else 49 if i % 5 == 0 else 60)
            blinks.append(round((13 + 8 * math.sin(i / 3)) * seconds[-1] / 60))
        return dict(session_sec=count * 60 + 16, total=sum(blinks),
                    minute_history=blinks, minute_valid_seconds=seconds,
                    minute_times=[f"09:{i:02}" for i in range(count)])

    def check_rhythm():
        prefix = f"{mode}-{lang}-{width}-rhythm"
        monitor, stats = w.monitor.rhythm, w.stats.rhythm

        def expect(step, choice, minutes, latest):
            for page, panel in (("monitor", monitor), ("stats", stats)):
                checked = [key for key, button in panel.buttons.items() if button.isChecked()]
                check(f"{prefix}/{step}/{page}", checked == [choice] and
                      panel.trend.windowMinutes() == minutes and
                      latest in panel.trend.accessibleDescription(),
                      [checked, panel.trend.windowMinutes(), panel.trend.accessibleDescription()])

        # Use both visible pickers as the source of a change, then return to
        # Auto. Check actual expansion after crossing each duration boundary.
        w._on_stats(dict(base, **session(60)))
        monitor.buttons[60].click()
        capture("monitor", "-60")
        plotted = monitor.trend.grab().toImage()
        w._on_nav("stats")
        settle()
        expect("from-monitor", 60, 60, "09:59")
        check(prefix + "/same-60-minute-plot", stats.trend.grab().toImage() == plotted)
        history = w.stats._chart.grab().toImage()
        stats.buttons[30].click()
        capture("stats", "-30")
        check(prefix + "/independent-bubbles", w.stats._chart.grab().toImage() == history)
        plotted = stats.trend.grab().toImage()
        w._on_nav("monitor")
        settle()
        expect("from-stats", 30, 30, "09:59")
        check(prefix + "/same-30-minute-plot", monitor.trend.grab().toImage() == plotted)
        monitor.buttons[15].click()
        settle()
        plotted = monitor.trend.grab().toImage()
        w._on_nav("stats")
        settle()
        expect("manual-15", 15, 15, "09:59")
        check(prefix + "/same-15-minute-plot", stats.trend.grab().toImage() == plotted)
        stats.buttons[None].click()
        w._on_nav("monitor")
        settle()
        expect("auto-restored", None, 60, "09:59")
        for count, minutes in ((15, 15), (16, 30), (30, 30), (31, 60)):
            w._on_stats(dict(base, **session(count)))
            app.processEvents()
            expect(f"auto-{count}", None, minutes, f"09:{count-1:02}")
        w._on_stats(base)
        app.processEvents()
        expect("restored-base", None, 15, "09:14")

    base = dict(face=True, eye_open=True, eye_ratio=.93, measurement_valid=True,
                calibrating=False, no_blink=3.8, rate=17.3, rolling_rate=17.3,
                rolling_valid_seconds=60, microbreak_presence=676,
                alert_level=-1, sample_hz=29.6, **session(15))
    config.LANGUAGE = "zh"
    # Initialize to the fixture's ratio so a cold start and a stopped stream
    # use the same format during the language comparison.
    config.CAMERA_WIDTH, config.CAMERA_HEIGHT = fixture.width(), fixture.height()
    w = ui.DrylessApp(start_worker=False)
    try:
        w.show()
        w._set_camera_state("running")
        w._accept_camera = True
        for mode in ("light", "dark"):
            w._apply_theme(mode)
            colors(mode)
            for width, height in SIZES:
                w.resize(width, height)
                for lang in ("zh", "en"):
                    config.LANGUAGE = lang
                    w._on_language_changed()
                    w._on_nav("monitor")
                    w.monitor.tips._index = 0
                    w.monitor.tips.retranslate()
                    w.monitor.resetSession()
                    w._set_camera_state("off")
                    capture("off")
                    for reason in ("missing", "denied", "no-frame", "open", "disconnected"):
                        w._set_camera_state("error")
                        w._on_error("camera:" + reason)
                        capture(reason)
                    w.monitor.resetSession()
                    w._set_camera_state("running")
                    w._accept_camera = True
                    w._on_stats(base)
                    w._on_frame(fixture)
                    w.setPreviewVisible(False)
                    capture("hidden")
                    w.setPreviewVisible(True)
                    w._on_frame(fixture)
                    for state, extra in (("monitor", {}), ("lost", dict(eye_ratio=None, measurement_valid=False)),
                                         ("alert", dict(alert_level=1, no_blink=15.8))):
                        w._on_stats(dict(base, **extra))
                        capture(state)
                    w._on_stats(base)
                    if width == 1240:
                        w.titlebar._lang_btn.click()
                        popup("language", w.titlebar._language_menu)
                    check_rhythm()
                    w._on_nav("stats")
                    capture("stats")
                    w._on_nav("settings")
                    for i in (0, 1, 3, 2):
                        w.settings._show_tab(i)
                        capture(f"settings{i}")
                    w.settings._min_closed.setValue(60)
                    capture("manual")
                    w.settings._closure_modes[1].click()
                    capture("frames")
                    check(f"{mode}-{lang}-{width}-frames/value", config.MIN_CLOSED_MS == 0 and config.MIN_CLOSED_FRAMES == 2)
                    w.settings._closure_modes[0].click()
                    check(f"{mode}-{lang}-{width}-time/value", config.MIN_CLOSED_MS == 60 and config.MIN_CLOSED_FRAMES == 0)
                    w.settings._min_closed.setValue(0)
        # Repeat transitions on the same, fully populated widget tree.
        for index, appearance in enumerate(("light", "dark", "light")):
            w._apply_theme(appearance)
            w._on_nav("monitor")
            w._on_frame(fixture)
            w._on_stats(base)
            settle()
            label = f"cycle{index}/{appearance}"
            check(f"{label}/theme", T.DARK == (appearance == "dark"))
            colors(label)
            previous = report["geometry"][f"{appearance}-en-monitor-1100"]
            current = {k: rect(v).getRect() for k, v in controls(w, "monitor").items()}
            check(f"{label}/stable", current == previous)
            check(f"{label}/window", T.C_BG in w._root.styleSheet())
    finally:
        w.close()
        w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        history_store.shutdown()


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portrait", type=Path, help="Approved public JPEG only")
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    OUT = args.output
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(ROOT))
    report = {"checks": [], "screens": {}, "geometry": {}, "exceptions": [],
              "method": "Offscreen Qt window grabs, synthetic stats, public fixture via MediaPipe. "
                        "Token contrast uses sRGB luminance. Fixed control rectangles in window "
                        "coordinates must be identical across languages. Text probes use Qt font "
                        "advances for single lines and heightForWidth on wrapped labels. "
                        "Custom painting, rich text and actual pixels still require human review.",
              "public_fixture_sha256": EXPECTED_HASH}
    previous_hook = sys.excepthook
    sys.excepthook = lambda *exc: report["exceptions"].append("".join(traceback.format_exception(*exc)))
    try:
        with tempfile.TemporaryDirectory(dir=OUT) as folder:
            os.environ["DRYLESS_DATA_DIR"] = folder
            history(Path(folder))
            from PyQt6.QtWidgets import QApplication
            import ui
            from main import GLOBAL_QSS
            app = QApplication([])
            app.setStyle("Fusion")
            app.setQuitOnLastWindowClosed(False)
            ui.load_bundled_fonts()
            app.setFont(ui.fnt(13))
            app.setStyleSheet(GLOBAL_QSS)
            report["device_pixel_ratio"] = app.devicePixelRatio()
            with patch("cv2.VideoCapture", side_effect=AssertionError("Camera forbidden")) as cam, \
                    patch.object(ui.DetectorWorker, "start", side_effect=AssertionError("No worker")) as worker:
                run(app, portrait(args.portrait), report)
                report["checks"].append({"name": "no-camera-or-worker",
                                         "pass": not cam.called and not worker.called})
    except Exception:
        report["exceptions"].append(traceback.format_exc())
    finally:
        sys.excepthook = previous_hook
    failures = [c for c in report["checks"] if not c["pass"]]
    report["passed"] = not failures and not report["exceptions"]
    (OUT / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
    print(json.dumps({"checks": len(report["checks"]), "screens": len(report["screens"]),
                      "failures": len(failures), "examples": failures[:5], "errors": report["exceptions"][:2]}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
