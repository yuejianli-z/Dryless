"""Packaged-app checks. Uses a temporary profile set by main.py before imports."""
from pathlib import Path
import hashlib
import json
import platform
import sys
import traceback
import wave

def run(app, output, camera=False):
    from PyQt6.QtCore import QTimer, QCoreApplication, QEvent
    from PyQt6.QtWidgets import QAbstractScrollArea
    import config
    import ui
    from version import VERSION
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    report = {'version': VERSION, 'frozen': bool(getattr(sys, 'frozen', False)),
              'platform': platform.platform(), 'mode': 'camera' if camera else 'self-test',
              'checks': [], 'errors': []}
    output = Path(output).resolve()
    window = None
    def check(name, condition):
        report['checks'].append({'name': name, 'passed': bool(condition)})
        if not condition:
            raise AssertionError(name)
    old_hook = sys.excepthook
    sys.excepthook = lambda kind, value, tb: report['errors'].append(''.join(traceback.format_exception(kind, value, tb)))
    try:
        manifest = json.loads((base / 'release-assets.json').read_text(encoding='utf-8'))
        for name, expected in manifest.items():
            check('resource:' + name, hashlib.sha256((base / name).read_bytes()).hexdigest() == expected)
        for family in ('polite', 'sharp', 'original', 'blip'):
            for level in range(3):
                with wave.open(str(base / 'sounds' / family / f'alert{level}.wav'), 'rb') as sound:
                    check(f'wav:{family}:{level}', sound.getnframes() > 0 and sound.getsampwidth() == 2)
        # Exercise the packaged timer, not just the reported version label.
        from microbreak import MicrobreakController
        clock = MicrobreakController()
        early = []
        for second in range(1200):
            if clock.update(True, second)['started']:
                early.append(second)
        check('microbreak-no-early-trigger', not early)
        check('microbreak-at-20-minutes', clock.update(True, 1200)['started'])
        from blink_motion import BlinkMotion, EyeState, OpenEyeClock
        motion = BlinkMotion()
        side = (.216, .375)
        turn = [(.30, .30)] * 12 + [side] * 2 + [(.0648, .18)] + [side] * 10
        check('turn-and-blink-once',
              sum(motion.sample(i / 15, v, .40, 0) for i, v in enumerate(turn)) == 1)
        for i in range(45):
            motion.sample(3 + i / 15, (.08, .08), .40, 0)
        check('closed-reacquisition-stays-quiet', motion.calibrating and not motion.valid)
        eyes = OpenEyeClock()
        for tick in range(71):
            eyes.sample(tick / 10, EyeState.OPEN)
        eyes.sample(7.1, EyeState.ABSENT)
        eyes.sample(7.2, EyeState.OPEN)
        check('eyes-missing-freezes-timer', abs(eyes.elapsed - 7.) < 1e-8)
        for tick in range(73, 83):
            eyes.sample(tick / 10, EyeState.CLOSED if tick < 81 else EyeState.RESTING)
        check('eyes-rest-suppresses-reminders', not eyes.running and eyes.elapsed == 0.)
        eyes.sample(8.3, EyeState.OPEN)
        check('eyes-fresh-start', eyes.running and eyes.elapsed == 0.)
        from live_metrics import ObservedBlinkWindows
        clock = OpenEyeClock()
        motion = BlinkMotion()
        windows = ObservedBlinkWindows(0.)
        hits = 0
        for i, pair in enumerate([(.08, .08)] * 100 + [(.30, .30)] * 50 +
                                 [(.08, .08)] * 650 + [(.30, .30)] +
                                 [(.08, .08)] * 2 + [(.30, .30)]):
            now = i / 10
            hit = motion.sample(now, pair, .60, 0)
            hits += hit
            clock.sample(now, motion.state, hit)
            live = windows.sample(now, motion.state, hit)
            if i == 99:
                check('cold-closed-no-alert', motion.state == EyeState.CALIBRATING
                      and not clock.running and live['valid_seconds'] == 0.)
            if i == 799:
                check('rest-no-exposure', motion.state == EyeState.RESTING
                      and live['valid_seconds'] == 0. and live['rate'] is None)
            if i == 800:
                check('wake-no-blink', clock.running and clock.elapsed == 0. and hits == 0)
        check('first-real-blink-after-rest', hits == live['blinks'] == 1 and clock.elapsed == 0.)
        from blink_motion import MonitorStatus
        status = MonitorStatus()
        for i, sample in enumerate([(.30, .30)] * 20 + [(.08, .08)] * 2 + [(.24, .25)] * 3):
            motion.sample(90 + i / 20, sample, .75, 0)
        check('reopening-is-observed', motion.state == EyeState.OPENING)
        status.sample(0., EyeState.OPEN)
        check('short-blink-stable-label', status.sample(.4, EyeState.UNKNOWN) == EyeState.OPEN)
        check('prolonged-loss-still-visible', status.sample(.8, EyeState.UNKNOWN) == EyeState.UNKNOWN)
        motion = BlinkMotion()
        opened = ((.088, .043), (.98, .97))
        closed = ((.01, .01), (.03, .01))
        trace = [opened] * 12 + [closed] * 2 + [opened] * 5 + [closed] * 65
        hits = [motion.sample(i / 30, pair, .75, 0, scores=scores)
                for i, (pair, scores) in enumerate(trace)]
        check('narrow-eye-blink', sum(hits) == 1 and hits[14])
        check('sustained-two-eye-closure', motion.state == EyeState.RESTING)
        from PyQt6.QtGui import QFontDatabase
        for family in ('Dryless Sans', 'Dryless CJK'):
            check('font:' + family, family in QFontDatabase.families())
        # MediaPipe really creates its native task and processes a synthetic frame.
        check('camera-off-lazy-import', 'cv2' not in sys.modules and 'mediapipe' not in sys.modules)
        import time
        window = ui.DrylessApp(start_worker=False)
        window.show()
        app.processEvents()
        report['window_ready_perf_ns'] = time.perf_counter_ns()
        check('window-first-paint-before-camera-imports',
              'cv2' not in sys.modules and 'mediapipe' not in sys.modules)
        from capture_policy import CapturePolicy, limit_opencv_threads
        import cv2
        limit_opencv_threads()
        check('opencv-thread-limit', cv2.getNumThreads() <= 2)
        if sys.platform == 'win32':
            for backend in (cv2.CAP_MSMF, cv2.CAP_DSHOW):
                registry = cv2.videoio_registry
                check('camera-backend-' + registry.getBackendName(backend),
                      registry.hasBackend(backend) and registry.isBackendBuiltIn(backend))
        from PyQt6.QtGui import QImageReader
        for asset in ('icon.png', 'assets/icons/desktop-eye-sage.ico'):
            check('decode-' + asset, not QImageReader(str(base / asset)).read().isNull())
        from blink_detector import BlinkDetector
        import numpy as np
        detector = BlinkDetector()
        try:
            blank = np.zeros((480, 640, 3), dtype=np.uint8)
            detector.process_frame(blank)
            check("pinned-landmark-converter", detector._adapter is not None)
            check('model-loaded-no-face-on-black', not detector.face_detected)
            from eye_classifier import EyeClassifier
            def eye_at(x):
                return .25, 20., [(x - 10, 80), None, None, (x + 10, 80)]
            # Numeric fingerprint of the exact ONNX file, input transform
            # and output order. Flat patches are never valid observations.
            inputs = blank.copy()
            inputs[:, 120:] = 127
            pair = EyeClassifier().predict(inputs, eye_at(80), eye_at(160))
            check('eye-classifier-batch', pair is not None and pair[0] > .9 and pair[1] < .1)
            from person_presence import PresenceTracker
            presence = PresenceTracker()
            try:
                states = [presence.sample(t, blank, False) for t in (0., .46, .83)]
                check('person-model-no-body-on-black', states == ['checking', 'checking', 'away'])
            finally:
                presence.close()
            policy = CapturePolicy()
            for i in range(6):
                policy.observed(i / 15, blank, False, False)
            check('quiet-hidden-skips', not policy.should_detect(
                blank, 12, .40, 2, False, detector))
            check('visible-resumes-immediately', policy.should_detect(
                blank, 13, .41, 2, True, detector))
        finally:
            detector.release()
        if camera:
            config.SOUND_ENABLED = False
            window.worker.setSoundEnabled(False)
            from camera_access import camera_interfaces, access_denied
            seen = {'frames': 0, 'samples': 0, 'running_sessions': 0, 'attempts': [],
                    'video_interface': camera_interfaces(), 'denied': access_denied()}

            def start_session():
                row = {'frames': 0, 'samples': 0, 'ready': False, 'reason': None}
                seen['attempts'].append(row)
                window.setCameraEnabled(True, persist=False)
                worker = window.worker
                # A retry replaces the worker. Observe both sessions independently.
                def capture():
                    if not row['ready']:
                        row['ready'] = True
                        seen['running_sessions'] += 1
                def count(field):
                    row[field] += 1
                    seen[field] += 1
                def failed(message):
                    row['reason'] = message if message.startswith("camera:") else "start-failed"
                worker.captureReady.connect(capture)
                worker.frameReady.connect(lambda: count('frames'))
                worker.stats.connect(lambda _: count('samples'))
                worker.errorReported.connect(failed)
                if not worker.isRunning() and worker._stop_requested.is_set():
                    failed("start-failed")

            def stop_first():
                window.setCameraEnabled(False, persist=False)
                check('camera-stop-clears-preview', window.monitor.camera._frame is None)
            QTimer.singleShot(0, start_session)
            QTimer.singleShot(5300, stop_first)
            QTimer.singleShot(7100, start_session)
            QTimer.singleShot(12600, app.quit)
            app.exec()
            report['camera'] = seen
            for key, condition in (
                ('real-camera-reopens-second-session', seen['running_sessions'] == 2),
                ('real-camera-frames', all(a['frames'] >= 5 for a in seen['attempts'])),
                ('real-camera-detection-samples', all(a['samples'] >= 5 for a in seen['attempts'])),
            ):
                report['checks'].append({'name': key, 'passed': condition})
            report['errors'].extend(a['reason'] for a in seen['attempts'] if a['reason'])
        else:
            from PyQt6.QtTest import QTest
            from datetime import datetime, timedelta
            import history_store
            from blink_motion import BlinkMotion
            motion = BlinkMotion()
            for i in range(10):
                motion.sample(i / 10, (.30, .30), .40, 0)
            check('blink-side-closed', not motion.sample(1., (.09, .144), .40, 0))
            check('blink-side-reopened', motion.sample(1.06, (.30, .30), .40, 0))
            check('blink-no-repeat', not motion.sample(1.12, (.30, .30), .40, 0))
            for minimum in (60, 61):
                motion = BlinkMotion()
                for i in range(10):
                    motion.sample(i / 10, (.30, .30), .40, minimum)
                steps = ((0, .15), (20, .09), (60, .09), (80, .15), (140, .30))
                events = [motion.sample(1 + t / 1000, (x, x), .40, minimum) for t, x in steps]
                check('blink-duration-' + str(minimum), events == [False] * 4 + [minimum == 60])
            for closed in (1, 2):
                motion = BlinkMotion()
                samples = [(.30, .30)] * 10 + [(.07, .08)] * closed + [(.30, .30)] * 2
                count = sum(motion.sample(i / 30, eyes, .40, 0, 2) for i, eyes in enumerate(samples))
                check(f"blink-consecutive-{closed}", count == int(closed == 2))
            window.settings._closure_modes[1].click()
            check("closure-mode-switch", config.MIN_CLOSED_FRAMES == 2 and config.MIN_CLOSED_MS == 0)
            window.settings._closure_modes[0].click()
            check("closure-auto-restore", not config.MIN_CLOSED_FRAMES and not config.MIN_CLOSED_MS)
            check("star-sidebar", window.sidebar._star_prompt is not None)
            preferences = window.settings.preferences
            window.settings._show_tab(3)
            check("login-opt-in", not preferences.switches["login"].isEnabled()
                  and not config.AUTOSTART_ASKED and not config.CAMERA_ENABLED_ON_START)
            preferences.switches["OFFLINE_MODE"].click()
            check("offline-blocks-updates", config.OFFLINE_MODE
                  and not window.settings.updates.checker.check(manual=True)
                  and not window.settings.updates.action.isEnabled())
            check("offline-blocks-links", not window.sidebar._project_button.isEnabled()
                  and not window.settings._project_link.isEnabled()
                  and not window.settings._feedback_link.isEnabled())
            preferences.switches["OFFLINE_MODE"].click()
            check("exit-offline-restores-controls", not config.OFFLINE_MODE
                  and window.settings.updates.action.isEnabled())
            window.settings._show_tab(0)
            stamp = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
            day = stamp.date()
            for i, (blinks, valid) in enumerate(((10, 30.), (0, 0.))):
                history_store.append_minute_async(blinks, i, stamp + timedelta(minutes=i),
                    valid, session_id='test').result(timeout=5)
            rows = history_store.summary_async(day, day, False).result(timeout=5)[0][day]
            check('history-weighted-rate', len(rows) == 1 and rows[0]['minutes'] == .5
                  and rows[0]['blinks'] == 10 and rows[0]['missing'] == 1)
            exported = list(history_store.export_rows(day, day))
            check('history-export-missing', len(exported) == 2 and exported[0][4:6] == (10, 30.)
                  and exported[1][4:7] == (None, 0., 'insufficient_tracking'))
            import threading
            csv_file = Path(config.DATA_DIR) / 'check.csv'
            records = history_store.export_csv_async(
                day, day, csv_file, threading.Event()).result(timeout=5)
            check('history-atomic-export', records == 2 and csv_file.exists()
                  and 'insufficient_tracking' in csv_file.read_text(encoding='utf-8-sig'))
            geometry = {}
            for lang in ('zh', 'en'):
                config.LANGUAGE = lang
                window._on_language_changed()
                for width, height in ((1100, 700), (1240, 780)):
                    window.resize(width, height)
                    for page in ('monitor', 'stats', 'settings'):
                        window._on_nav(page)
                        app.processEvents()
                        QTest.qWait(45)
                        pane = getattr(window, page)
                        check(f'{lang}/{width}/{page}/no-scroll', all(
                            child.verticalScrollBar().maximum() == 0
                            for child in pane.findChildren(QAbstractScrollArea) if child.isVisible()))
                        key = (width, height, page)
                        dimensions = (window.sidebar.geometry().getRect(), window.stack.geometry().getRect())
                        if lang == 'zh':
                            geometry[key] = dimensions
                        else:
                            check(f'{width}/{page}/language-layout', dimensions == geometry[key])
            window._on_history_error("injected error")
            window._on_nav('stats')
            for _ in range(100):
                if window.stats._pending is None:
                    break
                QTest.qWait(10)
            check('history-write-warning-survives-refresh', window.stats._pending is None
                  and 'could not be saved' in window.stats._status.text())
            window._on_nav('monitor')
            worker = window.worker
            for mode in ('dark', 'light'):
                window._apply_theme(mode)
                app.processEvents()
                check('theme-' + mode, ui.T.DARK == (mode == 'dark')
                      and window.worker is worker and not worker.isRunning()
                      and ui.T.C_BG in window._root.styleSheet())
            window._on_nav('settings')
            settings = window.settings
            settings._show_tab(1)
            app.processEvents()
            from PyQt6.QtCore import QPoint
            def bounds(button):
                return button.rect().translated(button.mapTo(window, QPoint()))
            toggle = settings._appearance_buttons['dark']
            anchor = bounds(toggle)
            toggle.click()
            app.processEvents()
            check('warm-default', ui.T.DARK and ui.T.APPEARANCE == 'warm'
                  and ui.T.C_BG == '#201E1C' and toggle.isChecked())
            for mode in ('light', 'dark', 'light'):
                settings._appearance_buttons[mode].click()
                app.processEvents()
                stored = json.loads(Path(config._CONFIG_FILE).read_text(encoding='utf8'))
                check('appearance-' + mode, stored['THEME_MODE'] == mode
                      and ui.T.APPEARANCE == ('warm' if mode == 'dark' else 'light')
                      and all(b.isChecked() == (k == mode) for k, b in settings._appearance_buttons.items())
                      and ui.T.C_BG in window._root.styleSheet()
                      and ui.T.BRAND in window.sidebar._project_button.styleSheet()
                      and ui.T.CHOICE in toggle.styleSheet()
                      and window.worker is worker and not worker.isRunning()
                      and anchor == bounds(toggle))
            window._on_nav('monitor')
            window.setPaused(True)
            check('pause-propagation', window.worker._paused)
            window.setPaused(False)
            check('resume-propagation', not window.worker._paused)
            # Dispatch actual audio once, then cancel; no full-volume surprise during QA.
            import alert
            errors = []
            token = alert.AUDIO.play([alert.sound_file(0, 'blip')], 'package-check', on_error=errors.append)
            QTest.qWait(150)
            alert.AUDIO.stop('package-check')
            check('audio-dispatch-and-stop', token is not None and not errors)
    except BaseException:
        report['errors'].append(traceback.format_exc())
    finally:
        if window is not None:
            window.close()
            app.processEvents()
            if window.worker.isRunning():
                window.worker.wait(5000)
            # Self-test does not run app.exec(): destroy widgets while QApplication
            # and Python event filters are alive, rather than at interpreter teardown.
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()
        sys.excepthook = old_hook
        report['passed'] = not report['errors'] and all(x['passed'] for x in report['checks'])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if report['passed'] else 1
