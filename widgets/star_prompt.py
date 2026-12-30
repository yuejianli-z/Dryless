"""An optional, local one-time request in the sidebar's spare reminder space."""
from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

import config
import theme as T
from widgets.soft_icon import SoftIcon


class _Bubble(QPushButton):
    """A child control, never a popup window. It does not grab keyboard focus."""

    def __init__(self, side):
        super().__init__(side.alert_host)
        self.hide()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.clicked.connect(side._project_button.click)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 10, 18)
        layout.setSpacing(4)
        self.title = QLabel()
        self.title.setFont(T.ui_font(13, 600))
        heading = QHBoxLayout()
        heading.setSpacing(5)
        heading.setContentsMargins(0, 0, 20, 0)
        self.eye = SoftIcon("brand_eye", size=22, glyph_size=22, tile=False)
        heading.addWidget(self.eye)
        heading.addWidget(self.title, 1)
        layout.addLayout(heading)
        self.body = QLabel()
        self.body.setFont(T.ui_font(12))
        for label in (self.title, self.body):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.body)
        self.close_button = QPushButton("×", self)
        self.close_button.setFixedSize(24, 24)
        self.close_button.setFont(T.ui_font(16))
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retranslate()

    def retranslate(self):
        zh = config.LANGUAGE == "zh"
        self.title.setText("喜欢 Dryless？" if zh else "Like Dryless?")
        self.body.setText("在 GitHub 点颗星，\n让更多人发现 Dryless。" if zh else
                          "A star on GitHub helps\nothers find Dryless.")
        self.title.setStyleSheet(f"color:{T.S_TEXT};background:transparent;border:none;")
        self.body.setStyleSheet(f"color:{T.C_TEXT2};background:transparent;border:none;")
        self.close_button.setStyleSheet(
            f"QPushButton{{color:{T.C_TEXT2};border:none;border-radius:7px;background:transparent;}}"
            f"QPushButton:hover,QPushButton:focus{{background:{T.S_ACTIVE};color:{T.BRAND};}}")
        self.close_button.setAccessibleName("关闭提示" if zh else "Dismiss suggestion")
        self.setAccessibleName("Star on GitHub")
        self.setAccessibleDescription(self.body.text().replace("\n", " "))

    def fit(self):
        host = self.parentWidget()
        self.setGeometry(14, host.height() - 98, host.width() - 28, 94)
        self.close_button.move(self.width() - 29, 6)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height() - 7
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(0, 0, w, h), 12, 12)
        shape.moveTo(w/2-8, h)
        shape.lineTo(w/2+8, h)
        shape.lineTo(w/2+2, h+5)
        shape.quadTo(w/2, h+7, w/2-2, h+5)
        shape.closeSubpath()
        p.fillPath(shape, QColor(T.BRAND_SOFT if self.hasFocus() or self.underMouse() else T.C_CARD))
        p.end()


class StarPrompt(QObject):
    DWELL_MS = 4000
    VISIBLE_MS = 10000
    MINUTES = 20

    def __init__(self, side, stats, monitor):
        super().__init__(side)
        self.side, self.stats, self.monitor = side, stats, monitor
        self.marker = Path(config.DATA_DIR) / "star-prompt-seen"
        self.done = self.marker.exists()
        self.bubble = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._timeout)
        if not self.done:
            # Queue after the stats page applies its summary on the GUI thread.
            stats._loaded.connect(self._historyReady, Qt.ConnectionType.QueuedConnection)

    def _quiet(self):
        if self.side._status_key == "off":
            return True
        state = self.monitor._last_state or {}
        return (self.side._status_key == "detected" and state.get("eye_open")
                and not state.get("microbreak_active") and not self.monitor._alert_error)

    def _eligible(self):
        w = self.side.window()
        s = self.stats
        return (s.isVisible() and w.isActiveWindow() and not w.isMinimized()
                and not QApplication.activePopupWidget() and not QApplication.activeModalWidget()
                and s._pending is None and not s._load_error and not s._write_error
                and not s._import_error and not s._export_busy and self._quiet())

    def _historyReady(self, token, _future):
        if self.done or token != self.stats._request:
            return
        self.cancel()
        if not self._eligible():
            return
        # Reuse the selected summary. No extra I/O, per-frame polling or telemetry.
        minutes = 0.
        for day, rows in self.stats._days.items():
            if self.stats._start <= day <= self.stats._end:
                minutes += sum(r["minutes"] for r in rows)
                if minutes >= self.MINUTES:
                    self.side.window().installEventFilter(self)
                    self.timer.start(self.DWELL_MS)
                    break

    def _remember(self):
        self.done = True
        try:
            self.marker.parent.mkdir(parents=True, exist_ok=True)
            self.marker.touch(exist_ok=False)
            return True
        except OSError:
            # An unwritable profile or a second instance must never cause nagging.
            return False

    def _timeout(self):
        if self.done or not self._eligible() or not self._remember():
            self.cancel()
            return
        self.bubble = _Bubble(self.side)
        self.bubble.close_button.clicked.connect(self.cancel)
        self.side.alert_host.installEventFilter(self)
        self.bubble.fit()
        self.bubble.show()
        self.bubble.raise_()
        self.timer.start(self.VISIBLE_MS)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Hide, QEvent.Type.WindowDeactivate):
            self.cancel()
        elif event.type() == QEvent.Type.Resize and self.bubble:
            self.bubble.fit()
        return False

    def statusChanged(self):
        if self.timer.isActive() and not self._quiet():
            self.cancel()

    def dismiss(self):
        if not self.done:
            self._remember()
        self.cancel()

    def cancel(self):
        self.timer.stop()
        self.side.window().removeEventFilter(self)
        if self.bubble:
            self.side.alert_host.removeEventFilter(self)
            self.bubble.hide()
            self.bubble.deleteLater()
            self.bubble = None

    def retranslate(self):
        if self.bubble:
            self.bubble.retranslate()
