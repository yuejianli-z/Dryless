"""A live minute window shared by the monitor and the history screen."""
import math

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
)

import config
import theme as T
from live_metrics import MIN_VALID_SECONDS, frequency, normalized_exposure
from widgets.soft_icon import SoftIcon
from widgets.time_bubble_chart import rate_label
from widgets.trend_chart import TrendChart


def _tr(zh, en):
    return zh if config.LANGUAGE == "zh" else en


class RhythmSession(QObject):
    """Keep only completed live minutes. No queries or history writes on view changes."""

    samplesChanged = pyqtSignal()
    windowChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.window = None
        self.samples = self.times = self.rates = ()
        self._key = None
        self._cutoff = None

    def select(self, window):
        if window not in (None, 15, 30, 60):
            raise ValueError("Invalid live window")
        if self.window != window:
            self.window = window
            self.windowChanged.emit()

    def reset(self):
        self._key = None
        self.samples = self.times = self.rates = ()
        self.samplesChanged.emit()

    def clear(self, cutoff):
        # An already queued snapshot can still contain the cleared minutes.
        # Also exclude the unfinished minute spanning the clear operation.
        self._cutoff = cutoff
        self.reset()

    def update(self, state):
        counts = tuple(state.get("minute_history") or ())
        seconds = tuple(state.get("minute_valid_seconds") or ())
        times = tuple(state.get("minute_times") or ())
        start = state.get("last_minute_start")
        key = (counts, seconds, times, start)
        if self._key == key:
            return
        self._key = key
        samples, stamps = [], []
        for i in range(max(0, len(counts) - 60), len(counts)):
            if self._cutoff is not None and (
                start is None or start - (len(counts) - 1 - i) * 60 < self._cutoff
            ):
                continue
            stamps.append(times[i] if i < len(times) else None)
            sample = None
            if counts[i] is not None and i < len(seconds) and seconds[i] is not None:
                count = float(counts[i])
                duration = normalized_exposure(float(seconds[i]))
                if math.isfinite(count) and count >= 0 and MIN_VALID_SECONDS <= duration <= 60:
                    sample = (count, duration)
            samples.append(sample)
        self.samples, self.times = tuple(samples), tuple(stamps)
        self.rates = tuple(frequency(*s) if s else None for s in samples)
        self.samplesChanged.emit()

    def mean(self, minutes):
        blinks = duration = 0
        for sample in self.samples[-minutes:]:
            if sample is not None:
                blinks += sample[0]
                duration += sample[1]
        return frequency(blinks, duration) if duration else None


def _label(size, color, weight=400):
    label = QLabel()
    label.setFont(T.tabular_font(size, weight))
    label.setStyleSheet(f"color:{color};background:transparent;border:none;")
    return label


class RhythmPanel(QFrame):
    """Both pages share the window and data, but each keeps its own point selection."""

    def __init__(self, session=None, trailing=None):
        super().__init__()
        self.session = session if session is not None else RhythmSession(self)
        self.setObjectName("RecentPanel")
        self.setStyleSheet(f"QFrame#RecentPanel{{background:{T.C_CARD};border:none;"
                           f"border-radius:{T.R_CARD}px;}}")
        self.setFixedHeight(152)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 9, 18, 8)
        layout.setSpacing(5)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(SoftIcon("activity", size=24, glyph_size=15))
        self.title = _label(T.TYPE_SECTION, T.C_TEXT, 600)
        row.addWidget(self.title)
        row.addSpacing(8)
        self.average = _label(T.TYPE_CAPTION, T.C_TEXT2)
        self.mean = _label(17, T.BRAND, 600)
        self.mean.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.mean.setFixedWidth(self.mean.fontMetrics().horizontalAdvance("999.9") + 2)
        self.unit = _label(T.TYPE_CAPTION, T.C_TEXT2)
        for label in (self.average, self.mean, self.unit):
            row.addWidget(label)
        self.span = _label(T.TYPE_CAPTION, T.C_TEXT2)
        self.span.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.span.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.span, 1)

        self.picker = QFrame()
        self.picker.setObjectName("SessionPicker")
        self.picker.setStyleSheet(f"QFrame#SessionPicker{{background:{T.C_SURFACE};"
                                  f"border:none;border-radius:{T.R_SM + 2}px;}}")
        choices = QHBoxLayout(self.picker)
        choices.setContentsMargins(3, 3, 3, 3)
        choices.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for minutes in (None, 15, 30, 60):
            button = QPushButton()
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(T.segment_style())
            button.setFixedSize(56 if minutes is None else 68, 28)
            button.clicked.connect(lambda _, value=minutes: self.session.select(value))
            self.group.addButton(button)
            self.buttons[minutes] = button
            choices.addWidget(button)
        row.addWidget(self.picker)
        if trailing is not None:
            row.addWidget(trailing)
        layout.addLayout(row)
        self.trend = TrendChart()
        self.trend.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.trend, 1)
        self.session.samplesChanged.connect(self._samples_changed)
        self.session.windowChanged.connect(self._window_changed)
        self._window_changed()
        self._samples_changed()
        self.retranslate()

    def _window_changed(self):
        self.buttons[self.session.window].setChecked(True)
        self.trend.setWindow(self.session.window)
        self._summary()

    def _samples_changed(self):
        self.trend.setData(self.session.rates, samples=self.session.samples, times=self.session.times)
        self._summary()

    def _summary(self):
        n = self.trend.windowMinutes()
        rate = self.session.mean(n)
        self.mean.setText(rate_label(rate) if rate is not None else "—")
        stamps = self.session.times[-n:]
        span = ""
        if stamps and stamps[0] and stamps[-1]:
            span = f"{stamps[0]} – {stamps[-1]}" if len(stamps) > 1 else stamps[0]
        self.span.setText(span)
        self.span.setAccessibleName(span)

    def retranslate(self):
        self.title.setText(_tr("眨眼节律", "Blink rhythm"))
        self.average.setText(_tr("均值", "Avg"))
        self.unit.setText(_tr("次/分", "/min"))
        self.mean.setAccessibleDescription(_tr("窗口内眨眼总数除以有效监测时长。单分钟不足 30 秒不计入。",
                                               "Blinks per valid minute. Excludes minutes under 30 seconds."))
        self.picker.setAccessibleName(_tr("本次监测时间窗口", "Current session window"))
        for minutes, button in self.buttons.items():
            button.setText(_tr("自动", "Auto") if minutes is None else
                           _tr(f"{minutes} 分", f"{minutes} min"))
        self.trend.retranslate()
