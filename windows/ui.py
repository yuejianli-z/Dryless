"""
Dryless PyQt6 main window.

- Frameless desktop window with custom window controls
- Neutral workspace sidebar, white content area, and alert strip
- Monitor, stats, and settings screens
"""
from __future__ import annotations

import os
import sys
# Process-local Windows renderer: consistent gray text at fractional DPI.
# Keep an explicit caller platform override intact.
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "windows:fontengine=freetype")
import time
import math
import threading
from collections import deque

from uuid import uuid4
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QFrame, QStackedWidget, QGraphicsDropShadowEffect, QDialog,
)
from PyQt6.QtCore import (
    Qt, QTimer, QThread, QEvent, pyqtSignal, QPoint, QRectF, QSize,
)
from PyQt6.QtGui import (
    QColor, QFontDatabase, QFont, QImage, QPainter, QPen, QPainterPath,
    QMouseEvent, QIcon,
)

import config
from alert import AlertManager, AUDIO
from microbreak import MicrobreakController
from person_presence import PresenceTracker
from blink_motion import EyeState, MonitorStatus, OpenEyeClock
from camera_access import FRAME_TIMEOUT
from live_metrics import ObservedBlinkWindows
from stats_data import local_bucket_start
import history_store
from lifecycle import handle_message
from i18n import t

import theme as T
from widgets import Sidebar, TitleBar, AlertStrip
from widgets.rhythm_panel import RhythmSession
from widgets.window_frame import apply_window_shape
from widgets.interaction_policy import install_no_hover_popups
from screens.monitor import MonitorScreen
from screens.stats import StatsScreen
from screens.settings import SettingsScreen


# ═══════════════════════════════════════════════════════════════
# 字体加载
# ═══════════════════════════════════════════════════════════════
_FONT_LOADED = False


def _resource_base():
    if getattr(sys, "frozen", False):
        return sys._MEIPASS  # type: ignore
    return os.path.dirname(os.path.abspath(__file__))


def load_bundled_fonts():
    global _FONT_LOADED
    if _FONT_LOADED:
        return
    font_dir = os.path.join(_resource_base(), "assets", "fonts")
    if os.path.isdir(font_dir):
        for fname in os.listdir(font_dir):
            if fname.lower().endswith((".ttf", ".otf")):
                QFontDatabase.addApplicationFont(os.path.join(font_dir, fname))
    # Resolve the real Windows CJK bold face under the FreeType renderer.
    # Use installed system files; do not redistribute Microsoft fonts.
    if sys.platform == "win32":
        from PyQt6.QtGui import QTextLayout
        warmup = QTextLayout("监测", T.ui_font(24, 600))
        warmup.beginLayout()
        warmup.createLine()
        warmup.endLayout()
        warmup.glyphRuns()
        windows_directory = os.environ.get("WINDIR")
        if windows_directory:
            system_fonts = os.path.join(windows_directory, "Fonts")
            for filename in ("msyh.ttc", "msyhbd.ttc"):
                installed_font = os.path.join(system_fonts, filename)
                if os.path.isfile(installed_font):
                    QFontDatabase.addApplicationFont(installed_font)
    _FONT_LOADED = True


def fnt(size, weight=400):
    f = T.ui_font()
    f.setFamilies([T.FONT_UI] + T.FONT_FB)
    f.setPixelSize(int(size))
    wmap = {
        300: QFont.Weight.Light, 400: QFont.Weight.Normal,
        500: QFont.Weight.Medium, 600: QFont.Weight.DemiBold,
        700: QFont.Weight.Bold,
    }
    f.setWeight(wmap.get(weight, QFont.Weight.Normal))
    return f


# ═══════════════════════════════════════════════════════════════
# 检测线程
# ═══════════════════════════════════════════════════════════════
class DetectorWorker(QThread):
    captureReady = pyqtSignal()
    frameReady = pyqtSignal()
    stats = pyqtSignal(dict)
    alertTriggered = pyqtSignal(int)  # level
    errorReported = pyqtSignal(str)
    alertErrorReported = pyqtSignal(str)
    minuteCommitted = pyqtSignal()    # 每完成一个分钟桶时触发，通知统计页刷新
    historyError = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False
        self._stop_requested = threading.Event()
        # The QThread object and its timer live on the GUI thread. Only run()
        # touches the native camera, including release after a blocked read.
        self._read_lock = threading.Lock()
        self._pending_read = self._silenced_read = None
        self._read_watchdog = QTimer(self)
        self._read_watchdog.setInterval(100)
        self._read_watchdog.timeout.connect(self._check_read)
        self.started.connect(self._read_watchdog.start)
        self.finished.connect(self._read_watchdog.stop)
        self._paused = False
        self._sound_enabled = config.SOUND_ENABLED
        self._detector = None
        self._frame_lock = threading.Lock()
        self._latest_frame = None
        self._preview_enabled = False
        self._preview_generation = 0
        self._preview_pending = False
        self._foreground = False
        self._open_clock = OpenEyeClock()
        self._reset_clock = threading.Event()
        self._alert: AlertManager | None = None

        self._minute_history = deque(maxlen=60)
        self._minute_valid_history = deque(maxlen=60)
        self._session_start = time.time()
        self._session_monotonic = time.monotonic()
        self._reminder_elapsed = 0.0
        self._last_alert_round_seen = -1
        self._microbreak = MicrobreakController()
        self._micro_sound = False

    def setPresentation(self, foreground, preview):
        """Invalidate any in-flight preview on transitions, including fast hide/show."""
        self._foreground = bool(foreground)
        with self._frame_lock:
            if self._preview_enabled != preview:
                self._preview_generation += 1
                self._preview_enabled = bool(preview)
                self._latest_frame = None

    def _publish_frame(self, frame, generation):
        # The source is already BGR. Hand Qt a single owned copy and queue at
        # most one notification, even if painting stalls for several seconds.
        if not self._preview_enabled or generation != self._preview_generation:
            return
        h, w = frame.shape[:2]
        img = QImage(frame.data, w, h, frame.strides[0], QImage.Format.Format_BGR888).copy()
        with self._frame_lock:
            if not self._preview_enabled or generation != self._preview_generation:
                return
            self._latest_frame = img
            if self._preview_pending:
                return
            self._preview_pending = True
        self.frameReady.emit()

    def takeFrame(self):
        with self._frame_lock:
            image, self._latest_frame = self._latest_frame, None
            self._preview_pending = False
            return image

    def _update_reminders(self, state, blinked, now, *, presence=None):
        # Presence drives microbreaks. Only confirmed open eyes can start audio.
        reset = self._reset_clock.is_set()
        if reset:
            self._reset_clock.clear()
        present = (presence in ("person", "face") if presence is not None
                   else state != EyeState.ABSENT)
        micro = self._microbreak.update(present, now, self._paused)
        transition = micro['started'] or micro['ended']
        clock = self._open_clock
        was_open = clock.running
        blocked = self._paused or micro['active']
        clock.sample(now, EyeState.UNKNOWN if blocked else state, blinked and not blocked,
                     reset=reset or transition)
        if clock.restarted:
            self._last_alert_round_seen = -1
            if self._alert:
                self._alert.reset()
        if self._alert:
            # Stop an in-flight cue on the first closed or unreliable sample.
            # Preserve the alert stage across a dropout to avoid replaying it.
            stop_micro = self._micro_sound and state != EyeState.OPEN
            if transition or stop_micro or (was_open and not clock.running) or (blinked and not blocked):
                self._alert.stop()
                self._micro_sound = False
            if micro['started'] and state == EyeState.OPEN:
                self._alert.play_microbreak()
                self._micro_sound = True
        effective = round(clock.elapsed, 9)
        self._reminder_elapsed = effective
        level = -1
        if clock.running and not blocked:
            if effective >= config.NO_BLINK_ALERT_SEC:
                alert_round = int((effective - config.NO_BLINK_ALERT_SEC) // max(1, config.ALERT_INTERVAL_SEC))
                level = min(2, alert_round)
                if alert_round != self._last_alert_round_seen:
                    self._last_alert_round_seen = alert_round
                    self.alertTriggered.emit(level)
            if self._alert:
                self._alert.check_and_alert(effective)
        return level, micro

    def _save_minute(self, session_id, minute):
        stamp = local_bucket_start(self._session_start + minute.index * 60)
        history_store.append_minute_async(
            minute.blinks, minute.index, stamp, minute.valid_seconds,
            on_commit=self.minuteCommitted.emit, on_error=self.historyError.emit,
            session_id=session_id, bucket_monotonic=self._session_monotonic + 60 * minute.index)
        return stamp

    def request_stop(self):
        self._stop_requested.set()
        self._running = False
        if self._alert:
            self._alert.stop()
        self.requestInterruption()

    def stop(self):
        self.request_stop()
        return self.wait(1500)

    def setPaused(self, paused: bool):
        self._paused = bool(paused)
        self._reset_clock.set()
        if self._alert:
            self._alert.enabled = self._sound_enabled and not self._paused
            if self._paused:
                self._alert.stop()

    def setSoundEnabled(self, enabled: bool):
        self._sound_enabled = bool(enabled)
        if self._alert:
            self._alert.enabled = bool(enabled) and not self._paused
            if not enabled:
                self._alert.stop()

    def _read_frame(self, cap, deadline, *, opening=False):
        with self._read_lock:
            self._pending_read = (deadline, opening)
        try:
            if self._stop_requested.is_set() or time.monotonic() >= deadline:
                return False, None
            ok, frame = cap.read()
            # A queued GUI timeout might not have run when a blocked call
            # finally returns. Never revive that stream with its stale frame.
            if time.monotonic() >= deadline:
                return False, None
            return ok, frame
        finally:
            with self._read_lock:
                self._pending_read = None

    def _check_read(self):
        # Never time out a slow inference or a deliberate detection stride.
        # OpenEyeClock and ObservedBlinkWindows discard the gap on return.
        with self._read_lock:
            pending = self._pending_read
            if pending is None or self._stop_requested.is_set():
                return
            deadline, opening = pending
            now = time.monotonic()
            if now <= deadline - FRAME_TIMEOUT + OpenEyeClock.MAX_SPAN:
                return
            if self._silenced_read is not pending:
                self._silenced_read = pending
                if self._alert:
                    self._alert.stop()
            if now < deadline:
                return
            # The driver may still own the native call. Fence off its late
            # result now, and leave Retry disabled until the worker finishes.
            self._stop_requested.set()
        from camera_access import access_denied
        reason = "camera:no-frame" if opening else "camera:disconnected"
        self.errorReported.emit("camera:denied" if access_denied() else reason)

    def run(self):
        cap = None
        windows = None
        presence_tracker = PresenceTracker()
        try:
            if self._stop_requested.is_set():
                return
            try:
                from camera_access import CameraUnavailable, access_denied, camera_interfaces, open_capture
                if access_denied():
                    self.errorReported.emit("camera:denied")
                    return
                interfaces = camera_interfaces()
                import cv2
                from capture_policy import CapturePolicy, limit_opencv_threads
                limit_opencv_threads()
                def connect():
                    return open_capture(cv2, config.CAMERA_INDEX, config.CAMERA_WIDTH,
                                        config.CAMERA_HEIGHT, self._stop_requested, interfaces,
                                        read_frame=self._read_frame)
                # Probe virtual sources before paying the model startup cost
                # on machines with no physical capture interface.
                if interfaces is False:
                    cap, first_frame = connect()
                if self._stop_requested.is_set():
                    return
                from blink_detector import BlinkDetector
                if self._stop_requested.is_set():
                    return
                self._detector = BlinkDetector()
            except CameraUnavailable as error:
                if not self._stop_requested.is_set():
                    self.errorReported.emit(str(error))
                return
            except Exception as e:
                self.errorReported.emit(t("err_detector", e=e))
                return
            try:
                self._alert = AlertManager(on_error=self.alertErrorReported.emit)
                self._alert.enabled = self._sound_enabled and not self._paused
            except Exception as e:
                self._alert = None
                self.alertErrorReported.emit(t("err_alert", e=e))

            if self._stop_requested.is_set():
                return
            if cap is None:
                cap, first_frame = connect()
            if cap is None or self._stop_requested.is_set():
                return

            self._running = not self._stop_requested.is_set() and not self.isInterruptionRequested()
            self._session_start = time.time()
            started = time.monotonic()
            self._session_monotonic = started
            windows = ObservedBlinkWindows(started)
            monitor_status = MonitorStatus()
            session_id = uuid4().hex
            policy = CapturePolicy()
            last_ui = last_preview = -math.inf
            last_event = None
            minute_counts = minute_exposure = minute_times = ()
            clock_labels = deque(maxlen=60)
            last_minute_start = None
            frame_count = 0
            last_frame_at = started
            read_deadline = None

            while self._running and not self._stop_requested.is_set() and not self.isInterruptionRequested():
                if first_frame is not None:
                    ok, frame, first_frame = True, first_frame, None
                else:
                    # A worker busy processing the previous image was not
                    # waiting for the camera. Once reads begin, consecutive
                    # failures (including a final blocked read) share one deadline.
                    if read_deadline is None:
                        now = time.monotonic()
                        since = now if now - last_frame_at > OpenEyeClock.MAX_SPAN else last_frame_at
                        read_deadline = since + FRAME_TIMEOUT
                    try:
                        ok, frame = self._read_frame(cap, read_deadline)
                    except (cv2.error, OSError):
                        ok, frame = False, None
                if self._stop_requested.is_set():
                    break
                missing = not ok or frame is None or not frame.size or frame.ndim != 3 or frame.shape[2] != 3
                sample_time = time.monotonic()
                if not missing:
                    last_frame_at = sample_time
                    read_deadline = None
                    frame_count += 1
                    if frame_count == 1:
                        self.captureReady.emit()

                interval = max(1, config.PROCESS_EVERY_N_FRAMES)
                generation = self._preview_generation
                visible = self._preview_enabled
                if not missing and not policy.should_detect(frame, frame_count, sample_time, interval,
                                                            visible, self._detector):
                    continue
                draw = not missing and visible and sample_time - last_preview >= 0.060
                if missing:
                    self._detector.tracking_lost(sample_time)
                    blinked = False
                else:
                    frame, blinked, _, _ = self._detector.process_frame(
                        frame, now=sample_time, draw=draw)
                if self._stop_requested.is_set():
                    break
                state = self._detector.eye_state
                face = state != EyeState.ABSENT
                presence = presence_tracker.sample(sample_time, None if missing else frame, face)
                side_view = getattr(self._detector, "side_view", False)
                if not missing:
                    policy.observed(sample_time, frame, face, visible)
                display_state = monitor_status.sample(sample_time, state)
                valid = state in (EyeState.OPEN, EyeState.CLOSED, EyeState.OPENING, EyeState.RESTING)
                live = windows.sample(sample_time, state, blinked)
                previous_elapsed = self._reminder_elapsed
                level, micro = self._update_reminders(state, blinked, sample_time, presence=presence)
                for minute in live['completed']:
                    self._minute_history.append(float(minute.blinks))
                    self._minute_valid_history.append(minute.valid_seconds)
                    stamp = self._save_minute(session_id, minute)
                    clock_labels.append(stamp.strftime("%H:%M"))
                    last_minute_start = self._session_monotonic + minute.index * 60
                if live['completed']:
                    minute_counts = tuple(self._minute_history)
                    minute_exposure = tuple(self._minute_valid_history)
                    minute_times = tuple(clock_labels)
                if draw:
                    self._publish_frame(frame, generation)
                    last_preview = sample_time
                event = (state, display_state, presence, side_view, level, micro["active"],
                         self._paused, self._foreground)
                if (event != last_event or live['completed'] or blinked
                        or (previous_elapsed > 0 and self._reminder_elapsed == 0 and self._foreground)
                        or sample_time - last_ui >= (0.05 if self._foreground else 1.0)):
                    last_event = event
                    last_ui = sample_time
                    self.stats.emit({
                        "sample_time": sample_time,
                        "clock_running": self._open_clock.running,
                        "paused": self._paused,
                        "microbreak_active": micro["active"],
                        "microbreak_remaining": micro["remaining_seconds"],
                        "face": face,
                        "presence": presence,
                        "side_view": side_view,
                        "measurement_valid": valid,
                        "sample_hz": policy.sample_hz,
                        "mesh_hz": getattr(self._detector, "mesh_hz", None),
                        "eye_quality": getattr(self._detector, "eye_quality", "unavailable"),
                        "eye_scores": getattr(self._detector, "eye_scores", None),
                        "eye_state": state.value,
                        "display_eye_state": display_state.value,
                        "calibrating": state == EyeState.CALIBRATING,
                        "eye_open": state == EyeState.OPEN,
                        "eye_ratio": float(self._detector._ratio) if valid else None,
                        "rate": live["rate"],
                        "rolling_rate": live["rate"],
                        "rolling_valid_seconds": live["valid_seconds"],
                        "rolling_blinks": live["blinks"],
                        "reminder_elapsed": self._reminder_elapsed,
                        "microbreak_presence": micro["presence_seconds"],
                        "resting": state == EyeState.RESTING,
                        "no_blink": self._reminder_elapsed,
                        "total": int(self._detector.blink_count),
                        "alert_level": level,
                        "session_sec": int(sample_time - started),
                        "minute_history": minute_counts,
                        "minute_valid_seconds": minute_exposure,
                        "minute_times": minute_times,
                        "last_minute_start": last_minute_start,
                    })
                if missing:
                    remaining = read_deadline - time.monotonic()
                    if remaining <= 0:
                        if not self._stop_requested.is_set():
                            self.errorReported.emit("camera:denied" if access_denied() else "camera:disconnected")
                        break
                    self._stop_requested.wait(min(.03, remaining))

        except Exception as error:
            if not self._stop_requested.is_set():
                self.errorReported.emit(str(error))
        finally:
            self._running = False
            presence_tracker.close()
            if cap is not None:
                cap.release()
            if self._alert:
                self._alert.stop()
            if self._detector:
                self._detector.release()
                self._detector = None
            try:
                if windows is not None:
                    for minute in windows.finish():
                        self._save_minute(session_id, minute)
            finally:
                history_store.shutdown()


# ═══════════════════════════════════════════════════════════════
# 主窗口
# ═══════════════════════════════════════════════════════════════
class DrylessApp(QMainWindow):
    """无边框主窗口：1240×780。"""

    RESIZE_MARGIN = 6
    pausedChanged = pyqtSignal(bool)
    cameraStateChanged = pyqtSignal(str)
    soundChanged = pyqtSignal(bool)
    trayHidden = pyqtSignal()

    def __init__(self, start_worker=True):
        super().__init__()
        install_no_hover_popups()
        app = QApplication.instance()
        T.set_appearance(config.THEME_MODE, app)
        app.styleHints().colorSchemeChanged.connect(self._system_theme_changed)
        self.setWindowTitle("Dryless")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
        )
        self.setMinimumSize(1100, 700)
        self.resize(1240, 780)

        central = QWidget(self)
        self.setCentralWidget(central)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # root rounded card（无阴影 — 防止子控件文字抗锯齿出现色块）
        self._root = QWidget(central)
        self._root.setObjectName("RootCard")
        self._root.setStyleSheet(
            f"QWidget#RootCard{{background:{T.C_BG};"
            f"border:1px solid {T.C_BORDER}; border-radius:{T.R_WINDOW}px;}}"
        )
        outer.addWidget(self._root)

        lay = QHBoxLayout(self._root)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)

        # Sidebar
        self.sidebar = Sidebar(self._root)
        self.sidebar.closeClicked.connect(self._do_close)
        self.sidebar.minClicked.connect(self.showMinimized)
        self.sidebar.maxClicked.connect(self._toggle_max)
        self.sidebar.navChanged.connect(self._on_nav)
        self.sidebar.soundToggled.connect(self._on_sound)
        lay.addWidget(self.sidebar)

        # Content
        content = QWidget(self._root)
        content.setObjectName("Content")
        content.setStyleSheet(
            f"QWidget#Content{{background:{T.C_BG};"
            f"border-top-right-radius:{T.R_WINDOW}px;"
            f"border-bottom-right-radius:{T.R_WINDOW}px;}}"
        )
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)

        self.titlebar = TitleBar()
        self.titlebar.closeClicked.connect(self._do_close)
        self.titlebar.minClicked.connect(self.showMinimized)
        self.titlebar.maxClicked.connect(self._toggle_max)
        cv.addWidget(self.titlebar)

        # Stacked screens
        self.stack = QStackedWidget()
        self.stack.setStyleSheet(f"QStackedWidget{{background:{T.C_BG};}}")

        # Every page owns a fixed viewport; no page scrolling or clipped scroll area.
        def _wrap(w):
            inner = QWidget()
            inner.setObjectName('PageContainer')
            inner.setStyleSheet(f'QWidget#PageContainer{{background:{T.C_BG};}}')
            il = QVBoxLayout(inner)
            il.setContentsMargins(24, 0, 24, 18)
            il.setSpacing(0)
            il.addWidget(w, 1)
            return inner

        session = RhythmSession(self)
        self.monitor = MonitorScreen(session=session)
        self.stats = StatsScreen(session=session)
        self.sidebar.bindStarPrompt(self.stats, self.monitor)
        self.settings = SettingsScreen()
        self.settings.historyCleared.connect(session.clear)
        self.settings.historyChanged.connect(self.stats.history_changed)
        self.settings.historyChanged.connect(self.monitor._render_state)
        self.settings.cameraPolicySaved.connect(self.monitor.clear_camera_warning)
        self.settings.maintenanceFailed.connect(self.stats.report_maintenance)
        self.settings.offlineChanged.connect(self._set_offline)
        self._set_offline(config.OFFLINE_MODE)
        self.settings.updates.availabilityChanged.connect(self.sidebar._buttons['settings'].setUpdateAvailable)
        self.settings._project_link.clicked.connect(self.sidebar._star_prompt.dismiss)
        self.titlebar.setSoundControl(self.monitor._sound_button)
        for page in (self.monitor, self.stats, self.settings):
            self.titlebar.setPageHeader(page.page_header)
        self.titlebar.setPageHeader(self.monitor.page_header)
        self.settings.soundToggled.connect(self._on_sound_from_settings)
        self.settings.languageChanged.connect(self._on_language_changed)
        self.settings.themeChanged.connect(self._apply_theme)
        self.titlebar.languageChanged.connect(self._on_language_changed)
        self.monitor.statusChanged.connect(self.sidebar.setStatus)
        self.monitor._render_state()
        self.monitor.pauseToggled.connect(self.setPaused)
        self.monitor.previewToggled.connect(self.setPreviewVisible)
        self.monitor.retryCamera.connect(self.titlebar._camera_btn.click)
        self.monitor.soundToggled.connect(self._on_sound)
        self.monitor.settingsRequested.connect(lambda: self._on_nav("settings"))
        self.monitor.statisticsRequested.connect(lambda: self._on_nav("stats"))

        self.stack.addWidget(_wrap(self.monitor))
        self.stack.addWidget(_wrap(self.stats))
        self.stack.addWidget(_wrap(self.settings))

        cv.addWidget(self.stack, 1)
        lay.addWidget(content, 1)

        # Alerts never enter the content layout: the sidebar reserves a fixed slot.
        self.alert_strip = AlertStrip(self.sidebar.alert_host)
        self.alert_strip.dismissed.connect(self._dismiss_alert)
        self.sidebar.alert_host.layout().addWidget(self.alert_strip)


        # State
        self._dismissed_until_blink = False
        self._drag_pos: QPoint | None = None

        # Detector
        self._camera_state = "off"
        self._accept_camera = False
        self._tray_resident = False
        self._session_blocks = set()
        self._resume_camera = False
        self._pending_start = start_worker and config.CAMERA_ENABLED_ON_START
        self._offered_login = False
        self._quit_requested = False
        self._worker_started = False
        self.worker = self._new_worker()
        self.titlebar.cameraToggled.connect(self.toggleCamera)
        self._paused = False
        self._closing = False
        self._on_sound(config.SOUND_ENABLED)
        self.monitor.setPreviewVisible(config.SHOW_PREVIEW_ON_START)
        self._set_camera_state("off")
        self.sidebar.setStatus(self.monitor._status_key, self.monitor._status_lbl.text())
        apply_window_shape(self, T.R_WINDOW)
        if self._pending_start:
            QTimer.singleShot(300, self._start_worker)

    def _set_offline(self, offline):
        self.sidebar._project_button.setEnabled(not offline)
        prompt = self.sidebar._star_prompt
        if offline:
            prompt.cancel()
        prompt.done = offline or prompt.marker.exists()

    def nativeEvent(self, event_type, message):
        if (sys.platform == "win32" and bytes(event_type) == b"windows_generic_MSG"
                and hasattr(self, "_closing") and not self._closing):
            handle_message(self, message)
        # Leave the broadcast to Qt as well. Calling QWidget.nativeEvent
        # from the Python override can re-enter the native dispatch path.
        return False, 0

    def session_changed(self, reason, blocked):
        """Overlap lock, user switch and sleep without losing the original intent."""
        if self._closing:
            return
        if blocked:
            if reason == "lock" and not config.PAUSE_ON_LOCK:
                return
            self._session_blocks.add(reason)
            self._pending_start = False
            if self._camera_state in ("running", "starting"):
                self._resume_camera = config.RESUME_ON_UNLOCK
                self.setCameraEnabled(False, persist=False)
        else:
            self._session_blocks.discard(reason)
            self._resume_if_ready()

    def _resume_if_ready(self):
        if (self._closing or self._session_blocks or not self._resume_camera
                or self._camera_state == "stopping"):
            return
        self._resume_camera = False
        if config.RESUME_ON_UNLOCK and self._camera_state == "off":
            self.setCameraEnabled(True, persist=False)

    def show_window(self):
        if not self._closing:
            if self.isMinimized():
                self.showNormal()
            else:
                self.show()
            self.raise_()
            self.activateWindow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "sidebar"):
            self.sidebar.setFixedWidth(max(196,min(208,round(self.width()*.16))))

    # ── 窗口控制 ────────────────────────────────────
    def _new_worker(self):
        worker = DetectorWorker(self)
        # Queued events from a closed session must not revive the old UI.
        def forward(callback):
            return lambda *args: callback(*args) if worker is self.worker and self._accept_camera else None
        worker.captureReady.connect(forward(lambda: self._set_camera_state("running")))
        worker.frameReady.connect(forward(lambda: self._receive_frame(worker)))
        worker.stats.connect(forward(self._on_stats))
        worker.alertTriggered.connect(forward(self.monitor.on_alert_triggered))
        worker.errorReported.connect(forward(self._camera_error))
        worker.alertErrorReported.connect(forward(self._on_alert_error))
        worker.minuteCommitted.connect(self._refresh_visible_stats)
        worker.historyError.connect(self._on_history_error)
        worker.finished.connect(lambda: self._camera_finished(worker))
        return worker

    def _on_history_error(self, _message):
        self.stats.report_write_error()

    def _refresh_visible_stats(self):
        if self.stats.isVisible() and not self.isMinimized():
            self.stats.update_stats()
        else:
            self._stats_dirty = True

    def _sync_presentation(self):
        if not hasattr(self, "worker"):
            return
        visible = self.isVisible() and not self.isMinimized()
        foreground = visible and self.stack.currentIndex() == 0
        preview = (foreground and self._camera_state in ("starting", "running")
                   and self.monitor._preview_visible)
        self.worker.setPresentation(foreground, preview)
        if not preview and self.monitor.camera._frame is not None:
            self.monitor.camera.setFrame(None)
        if visible and self.stack.currentIndex() == 1 and getattr(self, "_stats_dirty", False):
            self._stats_dirty = False
            self.stats.update_stats()

    def _receive_frame(self, worker):
        frame = worker.takeFrame()
        if frame is not None and self._camera_state == "running" and self.monitor._preview_visible:
            self._on_frame(frame)

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_presentation()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync_presentation()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_presentation()

    def _system_theme_changed(self, scheme):
        if config.THEME_MODE == "system":
            self._apply_theme("system")

    def _apply_theme(self, mode):
        if mode not in ("light", "dark", "system"):
            return
        if mode != config.THEME_MODE:
            config.THEME_MODE = mode
            config.save_config()
        from widgets.soft_icon import icon
        self.setUpdatesEnabled(False)
        try:
            changed = T.set_appearance(mode, QApplication.instance(), self)
            self.settings._refresh_choices()
            if not changed:
                return
            self.sidebar.retranslate()
            self.sidebar._project_button.setIcon(icon("github", 18))
            self.titlebar._lang_btn.setIcon(icon("globe", 16))
            for button, kind in zip(self.settings._tabs, ("bell", "camera", "settings", "shield")):
                button.setIcon(icon(kind, 16))
            self.settings._project_link.setIcon(icon("github", 16))
            self.settings._feedback_link.setIcon(icon("feedback", 16))
            self.monitor._refresh_controls()
            self._set_camera_state(self._camera_state)
            self.alert_strip.setState(self.alert_strip._level, self.alert_strip._secs)
        finally:
            self.setUpdatesEnabled(True)

    def _set_camera_state(self, state):
        self._camera_state = state
        if state != "running":
            self.settings.setSampleRate(None)
        self._sync_presentation()
        from widgets.soft_icon import set_camera_active, icon as state_icon
        set_camera_active(state == 'running')
        self.sidebar._buttons['monitor']._refresh()
        current_icon = state_icon('eye', 256)
        self.setWindowIcon(current_icon)
        QApplication.instance().setWindowIcon(current_icon)
        self.titlebar.setCameraState(state)
        self.monitor.setCameraState(state)
        self.cameraStateChanged.emit(state)

    def _start_worker(self):
        # A later startup callback cannot override an explicit stop click.
        if self._pending_start and config.CAMERA_ENABLED_ON_START:
            self._pending_start = False
            self.setCameraEnabled(True, persist=False)

    def toggleCamera(self):
        self.setCameraEnabled(self._camera_state not in ("starting", "running"))

    def setCameraEnabled(self, enabled, persist=True):
        if persist:
            self._pending_start = self._resume_camera = False
        if enabled and self._session_blocks:
            return
        if self._closing or self._camera_state == "stopping":
            return
        if enabled and self._camera_state in ("running", "starting"):
            return
        if enabled and self.worker.isRunning():
            return
        if persist and config.REMEMBER_CAMERA:
            config.CAMERA_ENABLED_ON_START = bool(enabled)
            self.monitor.camera_preference_failed = config.save_config() is False
        if enabled:
            if self._worker_started or self.worker._stop_requested.is_set():
                previous = self.worker
                self.worker = self._new_worker()
                previous.deleteLater()
            self._worker_started = True
            self._accept_camera = True
            self._dismissed_until_blink = False
            self.monitor.resetSession()
            self.worker.setPaused(self._paused)
            self.worker.setSoundEnabled(config.SOUND_ENABLED)
            self._set_camera_state("starting")
            self.worker.start()
        else:
            self._accept_camera = False
            AUDIO.stop()
            self.alert_strip.setState(-1, 0)
            self.titlebar.setAlert(-1)
            self._set_camera_state("stopping" if self.worker.isRunning() else "off")
            self.worker.request_stop()

    def _camera_error(self, message):
        self._accept_camera = False
        AUDIO.stop()
        self._set_camera_state("error")
        self.titlebar._camera_btn.setEnabled(False)
        self._on_error(message)
        self.monitor._preview_button.setEnabled(False)
        self.worker.request_stop()

    def _camera_finished(self, worker):
        if worker is not self.worker:
            return
        self._accept_camera = False
        if self._camera_state != "error":
            self._set_camera_state("off")
        else:
            self.titlebar.setCameraState("error")
            self.monitor._preview_button.setEnabled(True)
        from widgets.soft_icon import clear_artwork
        clear_artwork()
        self.cameraStateChanged.emit(self._camera_state)
        self._resume_if_ready()

    def requestQuit(self):
        self._quit_requested = True
        self.close()

    def _do_close(self):
        self.close()

    def _toggle_max(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def closeEvent(self, e):
        # Modeless choices are direct children of this window. Closing the
        # window must never leave a floating prompt or imply consent.
        for dialog in self.findChildren(QDialog, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if dialog.isVisible():
                dialog.reject()
        if self._tray_resident and config.CLOSE_TO_TRAY and not self._quit_requested:
            e.ignore()
            self.hide()
            self.trayHidden.emit()
            return
        self._closing = True
        self.settings.updates.checker.shutdown()
        self._accept_camera = False
        AUDIO.stop()
        try:
            if not self.worker.stop():
                e.ignore()
                QTimer.singleShot(200, self.close)
                return
        except Exception as ex:
            print(f"[ui] Failed to stop detector thread: {ex}", file=sys.stderr)
        history_store.shutdown()
        from widgets.soft_icon import clear_artwork
        clear_artwork()
        super().closeEvent(e)
        if self._quit_requested or self._tray_resident:
            QApplication.instance().quit()

    # ── 拖拽移动（标题栏区域）────────────────────────
    def mousePressEvent(self, e: QMouseEvent):
        if e.button() == Qt.MouseButton.LeftButton:
            # The unified page heading is also the draggable window header.
            if e.position().y() < self.titlebar.height() and e.position().x() > self.sidebar.width():
                self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e: QMouseEvent):
        if self._drag_pos is not None and e.buttons() & Qt.MouseButton.LeftButton:
            if self.isMaximized():
                self.showNormal()
            self.move(e.globalPosition().toPoint() - self._drag_pos)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e: QMouseEvent):
        self._drag_pos = None
        super().mouseReleaseEvent(e)

    # ── 业务 ────────────────────────────────────────
    def _on_nav(self, name: str):
        titles = {
            "monitor": t("nav_monitor"),
            "stats": t("nav_stats"),
            "settings": t("nav_settings"),
        }
        self.sidebar.setActive(name)
        if name == "stats":
            self._stats_dirty = False
            self.stats.update_stats()
        if name == "settings":
            if self.settings.updates.release:
                self.settings._show_tab(1)
            self.settings.retranslate()
        self.titlebar.setPageHeader({"monitor": self.monitor, "stats": self.stats, "settings": self.settings}[name].page_header)
        self.stack.setCurrentIndex({"monitor": 0, "stats": 1, "settings": 2}[name])
        self._sync_presentation()

    def _on_sound(self, v):
        changed = config.SOUND_ENABLED != bool(v)
        config.SOUND_ENABLED = bool(v)
        if changed:
            config.save_config()
        self.sidebar.setSoundValue(v)
        self.settings.setSoundEnabled(v)
        self.monitor.setSoundEnabled(v)
        self.worker.setSoundEnabled(v)
        self.soundChanged.emit(bool(v))

    def _on_sound_from_settings(self, v):
        self._on_sound(v)

    def setPaused(self, paused):
        self._paused = bool(paused)
        self.worker.setPaused(paused)
        self.monitor.setPaused(paused)
        if paused:
            AUDIO.stop()
            self.titlebar.setAlert(-1)
            self.alert_strip.setState(-1, 0)
        self.pausedChanged.emit(self._paused)

    def setPreviewVisible(self, visible):
        config.SHOW_PREVIEW_ON_START = bool(visible)
        config.save_config()
        self.monitor.setPreviewVisible(visible)
        self._sync_presentation()

    def _on_language_changed(self):
        """Retranslate all UI components when language switches."""
        self.sidebar.retranslate()
        self.settings.retranslate()
        self.monitor.retranslate()
        self.stats.retranslate()
        self.titlebar._refresh_lang_btn()
        self.alert_strip.retranslate()
        self.titlebar.setCameraState(self._camera_state)
        # Update current titlebar title
        idx = self.stack.currentIndex()
        names = ["monitor", "stats", "settings"]
        if idx < len(names):
            self._on_nav(names[idx])

    def _dismiss_alert(self):
        self._dismissed_until_blink = True
        self.alert_strip.setState(-1, 0)

    def _on_frame(self, img: QImage):
        self.monitor.camera.setFrame(img)

    def _on_stats(self, s: dict):
        level = s["alert_level"]
        self.settings.setSampleRate(s.get("sample_hz"))
        if self.worker._preview_enabled:
            self.monitor.camera.setStatus(s["face"], s["eye_open"])

        if self._dismissed_until_blink and s["no_blink"] < 1.0 and s.get("measurement_valid", True):
            self._dismissed_until_blink = False
        can_alert = (s.get("eye_state") == EyeState.OPEN if "eye_state" in s else
                     s["face"] and s.get("eye_open", True) and s.get("measurement_valid", True)
                     and s.get("eye_ratio") is not None)
        effective_level = -1 if (self._dismissed_until_blink or self._paused
                                 or s.get("microbreak_active") or not can_alert) else level
        self.alert_strip.setState(effective_level, s["no_blink"])

        # 让 monitor 使用"显示用"级别
        if effective_level != level or s.get("paused") != self._paused:
            s = dict(s, alert_level=effective_level, paused=self._paused)
        self.monitor.update_state(s)
        if (not self._offered_login and not config.AUTOSTART_ASKED and self._accept_camera
                and s.get("face") and s.get("measurement_valid") and self.isVisible()
                and not self.isMinimized() and not QApplication.activeModalWidget()):
            self._offered_login = True
            self.settings.maybe_offer_autostart(self)

    def _on_alert_error(self, msg: str):
        print(f"[ALERT ERROR] {msg}", file=sys.stderr)
        self.monitor.setAlertError(msg)

    def _on_error(self, msg: str):
        print(f"[ERROR] {msg}", file=sys.stderr)
        self.titlebar.setAlert(-1)
        self.alert_strip.setState(-1, 0)
        self.monitor.setError(msg)


def _fmt_session(sec: int) -> str:
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h}h {m}m"
    return f"{m}m {s}s"
