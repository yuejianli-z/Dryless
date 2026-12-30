"""A small, synchronized breathing light for recognition and reminder state."""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QEvent, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication, QWidget, QSizePolicy

import theme as T


_STATES = {"off", "detected", "no_face", "waiting", "paused", "error", "alert_0", "alert_1", "alert_2", "alert_3"}


def _normalized(state):
    key = str(state)
    return key if key in _STATES else "waiting"


def state_color(state):
    """Return a fresh QColor, shared by the light and its adjacent text."""
    key = _normalized(state)
    if key.startswith("alert_"):
        return QColor(T.ALERT_LEVELS[min(2, int(key[-1]))]["c"])
    return QColor({
        "detected": T.SUCCESS,
        "no_face": T.WARN,
        "waiting": T.WAITING,
        "paused": T.C_TEXT3,
        "off": T.C_TEXT3,
        "error": T.DANGER,
    }[key])


class _PulseClock(QTimer):
    """One timestamp and one timer for all currently animated lights."""
    frame = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setTimerType(Qt.TimerType.PreciseTimer)
        self.setInterval(33)
        self.timeout.connect(self._tick)

    def subscribe(self, light):
        self.frame.connect(light.update)
        if not self.isActive():
            self.now = time.monotonic()
            self.start()

    def unsubscribe(self, light):
        self.frame.disconnect(light.update)
        if not self.receivers(self.frame):
            self.stop()

    def _tick(self):
        # Qt also disconnects a widget that was destroyed without a hide event.
        if not self.receivers(self.frame):
            self.stop()
            return
        self.now = time.monotonic()
        self.frame.emit()


class StatusLight(QWidget):
    """Stable 7 px core with an 18 px maximum, gently breathing halo.

    Only the halo changes. The core stays legible at every phase. All instances
    use the same clock, so the homepage and sidebar breathe together. A paused
    reminder is a static gray light; it does not imply that detection stopped.
    """

    def __init__(self, parent=None, size=18):
        super().__init__(parent)
        extent = max(18, int(size))
        self.setFixedSize(extent, extent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background:transparent;border:none;")
        self._state = "waiting"
        self._tracked_window = None
        self._animating = False
        app = QApplication.instance()
        self._timer = app.findChild(_PulseClock, options=Qt.FindChildOption.FindDirectChildrenOnly) or _PulseClock(app)
        self.setAccessibleName("Recognition status: waiting")

    def state(self):
        return self._state

    def color(self):
        return state_color(self._state)

    def setState(self, state):
        key = _normalized(state)
        if key == self._state:
            return
        self._state = key
        self.setAccessibleName("Reminder paused" if key == "paused" else "Recognition status: " + key.replace("_", " "))
        self._sync_timer()
        self.update()

    def _pulse(self, now=None):
        period = 2.4 if self._state.startswith("alert_") else 2.8
        if now is None:
            now = self._timer.now if self._animating else time.monotonic()
        phase = now % period / period
        return .5 - .5 * math.cos(math.tau * phase)

    def _sync_timer(self, *, hiding=False):
        visible = not hiding and self.isVisible() and not self.window().isMinimized()
        should_run = visible and self._state not in ("paused", "off", "error")
        if should_run == self._animating:
            return
        self._animating = should_run
        if should_run:
            self._timer.subscribe(self)
        else:
            self._timer.unsubscribe(self)

    def showEvent(self, event):
        super().showEvent(event)
        window = self.window()
        if window is not self._tracked_window:
            if self._tracked_window is not None:
                self._tracked_window.removeEventFilter(self)
            self._tracked_window = window
            window.installEventFilter(self)
        self._sync_timer()

    def hideEvent(self, event):
        self._sync_timer(hiding=True)
        super().hideEvent(event)

    def eventFilter(self, watched, event):
        if watched is self._tracked_window and event.type() == QEvent.Type.WindowStateChange:
            self._sync_timer()
        return super().eventFilter(watched, event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        center_x, center_y = self.width() / 2, self.height() / 2
        color = self.color()
        if self._state not in ("paused", "off"):
            # A stopped pipeline retains its red halo without waking the UI 30 times/s.
            pulse = .7 if self._state == "error" else self._pulse()
            radius = 5.5 + 3.5 * pulse
            halo = QColor(color)
            halo.setAlpha(round(10 + 30 * pulse))
            painter.setBrush(halo)
            painter.drawEllipse(QRectF(center_x - radius, center_y - radius, radius * 2, radius * 2))
        painter.setBrush(color)
        painter.drawEllipse(QRectF(center_x - 3.5, center_y - 3.5, 7, 7))
