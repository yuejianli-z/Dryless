"""Home: monitoring, reminder control, and a clearly scoped recent trend."""
from __future__ import annotations

import math
from PyQt6.QtCore import Qt, QPointF, QTimer, pyqtSignal, QSize
from PyQt6.QtGui import QPainter, QColor, QPen, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QPushButton,
    QStackedWidget, QSizePolicy, QStylePainter, QStyleOptionComboBox, QStyle,
)
import config
from microbreak import PRESENCE_MINUTES
from live_metrics import frequency, MIN_VALID_SECONDS, normalized_exposure
from widgets.time_bubble_chart import rate_label
import theme as T
from widgets import CameraView, TrendChart
from widgets.selection_popup import StyledComboBox
from widgets.status_light import StatusLight, state_color
from widgets.camera_sim import AspectRatioHost
from widgets.soft_icon import SoftIcon, icon
from widgets.care_tips import CareTips
from widgets.monitor_metrics import MonitorMetrics
from widgets.eye_diagnostics import EyeDiagnostics


def _tr(zh, en):
    return zh if str(config.LANGUAGE).lower().startswith("zh") else en


def _eye_state(state):
    """Use the detector's decision, with a fallback for older snapshots."""
    if state.get("eye_state") is not None:
        return state["eye_state"]
    if not state.get("face"):
        return "absent"
    if not state.get("measurement_valid", state.get("eye_ratio") is not None):
        return "calibrating" if state.get("calibrating", "measurement_valid" not in state) else "unknown"
    if state.get("resting"):
        return "resting"
    return "open" if state.get("eye_open", True) else "closed"


def _font(size=13, bold=False, weight=None):
    return T.tabular_font(size, weight if weight is not None else (600 if bold else 400))


def _label(size=13, color=None, bold=False, wrap=False, weight=None):
    label = QLabel()
    label.setFont(_font(size, bold, weight))
    label.setWordWrap(wrap)
    label.setStyleSheet(f"color:{color or T.C_TEXT};background:transparent;border:none;")
    return label


def _button(primary=False):
    button = QPushButton()
    button.setFont(_font(T.TYPE_CONTROL, weight=500))
    button.setMinimumHeight(34)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(
        f"QPushButton{{background:{T.BRAND_MID if primary else T.C_SURFACE};"
        f"color:{T.C_BG if primary else T.BRAND};border:1px solid "
        f"{T.BRAND_MID if primary else 'transparent'};border-radius:8px;padding:5px 10px;}}"
        f"QPushButton:hover{{background:{T.BRAND_HOVER if primary else T.BRAND_SOFT};}}"
        f"QPushButton:focus{{border-color:{T.CONTROL_FOCUS};}}"
        f"QPushButton:disabled{{background:{T.C_SURFACE};color:{T.C_TEXT3};border-color:transparent;}}"
    )
    return button


def _separator():
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background:{T.C_BORDER};border:none;")
    return line


class _WindowCombo(StyledComboBox):
    def paintEvent(self, event):
        painter = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        painter.setFont(self.font())
        painter.setPen(QColor(T.C_TEXT))
        painter.drawText(self.rect().adjusted(24, 0, -24, 0), Qt.AlignmentFlag.AlignCenter, self.currentText())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(T.C_TEXT2), 1.4))
        x, y = self.width() - 13, self.height() / 2
        painter.drawLine(QPointF(x - 4, y - 2), QPointF(x, y + 2))
        painter.drawLine(QPointF(x, y + 2), QPointF(x + 4, y - 2))


class _CameraHero(QWidget):
    """Fit the camera column to the source, with the status beside its real edge."""
    def bind(self, column, heading, tips, ratio):
        self._column = column
        self._heading = heading
        self._tips = tips
        self._ratio = ratio
        QTimer.singleShot(0, self._reflow)

    def setAspectRatio(self, ratio):
        self._ratio = ratio
        self._reflow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_column'):
            self._reflow()

    def _reflow(self):
        if not hasattr(self, '_column'):
            return
        margins = self.layout().contentsMargins()
        image_height = max(1, self.height() - margins.top() - margins.bottom()
                           - self._tips.height() - self._column.layout().spacing()
                           - self._heading.height() - 8 - 32)
        available = self.width() - margins.left() - margins.right() - self.layout().spacing()
        width = max(1, min(max(round(image_height * self._ratio) + 32, int(available * .45)),
                           int(available * .60), available - 408))
        if self._column.width() != width or self._column.minimumWidth() != width:
            self._column.setFixedWidth(width)


class MonitorScreen(QWidget):
    statusChanged = pyqtSignal(str, str)
    retryCamera = pyqtSignal()
    previewToggled = pyqtSignal(bool)
    pauseToggled = pyqtSignal(bool)
    soundToggled = pyqtSignal(bool)
    settingsRequested = pyqtSignal()
    statisticsRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._paused = False
        self._preview_visible = True
        self._sound_enabled = bool(config.SOUND_ENABLED)
        self._camera_state = "off"
        self.camera_preference_failed = False
        self._last_state = None
        self._side_view = False
        self._center_since = None
        self._live_samples = []
        self._history_key = None
        self._error = None
        self._alert_error = None
        self._alert_counts = [0, 0, 0]
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        self.page_header = QWidget(self)
        self.page_header.setFixedHeight(36)
        header = QHBoxLayout(self.page_header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        header.addWidget(SoftIcon("eye",size=26,glyph_size=15))
        self._page_title = _label(24, T.C_TEXT, True)
        header.addWidget(self._page_title)
        header.addStretch()

        hero = _CameraHero()
        hero.setMinimumHeight(280)
        hero.setObjectName("MonitorHero")
        hero.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        hero.setStyleSheet(f"QWidget#MonitorHero{{background:transparent;border:none;}}")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(0, 0, 0, 0)
        hero_layout.setSpacing(16)
        camera_column = QWidget()
        left_layout = QVBoxLayout(camera_column)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(16)
        camera_panel = QWidget()
        camera_panel.setObjectName("CameraPanel")
        camera_panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        camera_panel.setStyleSheet(f"QWidget#CameraPanel{{background:{T.C_CARD};border:none;border-radius:{T.R_CARD}px;}}")
        camera_layout = QVBoxLayout(camera_panel)
        camera_layout.setContentsMargins(16, 16, 16, 16)
        camera_layout.setSpacing(8)
        camera_header = QWidget()
        camera_header.setFixedHeight(34)
        camera_heading = QHBoxLayout(camera_header)
        camera_heading.setContentsMargins(0, 0, 0, 0)
        self._camera_title = _label(T.TYPE_SECTION, T.C_TEXT, True)
        camera_heading.addWidget(self._camera_title)
        camera_heading.addStretch()
        self._preview_button = _button()
        self._preview_button.setFixedHeight(32)
        self._preview_button.clicked.connect(self._toggle_preview)
        camera_heading.addWidget(self._preview_button)
        camera_layout.addWidget(camera_header)
        self._camera_stack = QStackedWidget()
        self._camera_stack.setStyleSheet("QStackedWidget{background:transparent;border:none;}")
        self._camera_stack.setMinimumSize(0, 0)
        self.camera = CameraView()
        self.camera.setMinimumSize(0, 0)
        self._camera_stack.addWidget(self.camera)
        hidden = QFrame()
        hidden.setObjectName('HiddenCamera')
        hidden.setStyleSheet(f'QFrame#HiddenCamera{{background:{T.C_SURFACE};border:none;border-radius:12px;}}')
        hidden_layout = QVBoxLayout(hidden)
        self._preview_hidden_title = _label(15, T.C_TEXT, True)
        self._preview_hidden_text = _label(T.TYPE_CAPTION, T.C_TEXT2, wrap=True)
        for label in (self._preview_hidden_title, self._preview_hidden_text):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hidden_layout.addStretch()
        hidden_layout.setSpacing(6)
        self._preview_glyph = SoftIcon('eye', size=64, glyph_size=54, tile=False)
        hidden_layout.addWidget(self._preview_glyph, 0, Qt.AlignmentFlag.AlignHCenter)
        hidden_layout.addWidget(self._preview_hidden_title)
        hidden_layout.addWidget(self._preview_hidden_text)
        hidden_layout.addStretch()
        self._camera_stack.addWidget(hidden)
        ratio = self.camera.frameAspectRatio()
        self._camera_host = AspectRatioHost(self._camera_stack, ratio=ratio, alignment=Qt.AlignmentFlag.AlignCenter)
        self.camera.frameAspectRatioChanged.connect(self._camera_host.setAspectRatio)
        self.camera.frameAspectRatioChanged.connect(hero.setAspectRatio)
        camera_layout.addWidget(self._camera_host, 1)
        self.tips = CareTips()
        left_layout.addWidget(camera_panel, 1)
        left_layout.addWidget(self.tips)
        # Occupy the existing tips slot only by request. The camera stays put.
        self._diagnostics = None
        self._diagnostics_enabled = False
        self._diagnostics_key = QShortcut(QKeySequence("Ctrl+Shift+D"), self)
        self._diagnostics_key.setAutoRepeat(False)
        self._diagnostics_key.activated.connect(self._toggle_diagnostics)
        hero_layout.addWidget(camera_column)
        hero.bind(camera_column, camera_header, self.tips, ratio)

        self._state_section = QWidget()
        self._state_section.setObjectName("StatePanel")
        self._state_section.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._state_section.setStyleSheet(f"QWidget#StatePanel{{background:{T.C_CARD};border:none;border-radius:{T.R_CARD}px;}}")
        self._state_section.setMinimumWidth(408)
        state_layout = QVBoxLayout(self._state_section)
        state_layout.setContentsMargins(18, 16, 18, 16)
        state_layout.setSpacing(5)
        self._status_lbl = _label(17, T.C_TEXT, True)
        self._status_lbl.setWordWrap(False)
        self._status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        status_header = QWidget()
        status_header.setFixedHeight(34)
        status_header.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        status_row = QHBoxLayout(status_header)
        status_row.setContentsMargins(0,0,0,0)
        status_row.setSpacing(9)
        self._status_dot = StatusLight(size=18)
        status_row.addWidget(self._status_dot)
        status_row.addWidget(self._status_lbl, 1)
        self._pause_button = _button()
        self._pause_button.clicked.connect(self._toggle_pause)
        status_row.addWidget(self._pause_button)
        state_layout.addWidget(status_header)
        self._message_body = _label(T.TYPE_CAPTION, T.C_TEXT2, wrap=True)
        state_layout.addWidget(self._message_body)
        self.metrics = MonitorMetrics()
        state_layout.addWidget(self.metrics, 1)
        # The sound control is reparented into the shared title bar by DrylessApp.
        self._sound_button = _button()
        self._sound_button.setCheckable(True)
        self._sound_button.clicked.connect(self._toggle_sound)
        self._sound_button.hide()
        hero_layout.addWidget(self._state_section, 1)
        root.addWidget(hero, 4)

        recent = QWidget()
        recent.setObjectName("RecentPanel")
        recent.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        recent.setStyleSheet(f"QWidget#RecentPanel{{background:{T.C_CARD};border:none;border-radius:{T.R_CARD}px;}}")
        recent.setFixedHeight(152)
        recent_layout = QVBoxLayout(recent)
        recent_layout.setContentsMargins(20, 10, 20, 10)
        recent_layout.setSpacing(5)
        trend_heading = QHBoxLayout()
        trend_heading.setSpacing(8)
        trend_heading.addWidget(SoftIcon("activity",size=24,glyph_size=15))
        self._trend_title = _label(T.TYPE_SECTION, T.C_TEXT, True)
        trend_heading.addWidget(self._trend_title)
        trend_heading.addSpacing(4)
        self._frequency_value = _label(17, T.BRAND, weight=600)
        self._frequency_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._frequency_unit = _label(T.TYPE_CAPTION, T.C_TEXT2)
        for label in (self._frequency_value, self._frequency_unit):
            trend_heading.addWidget(label)
        trend_heading.addStretch()
        self._window_combo = _WindowCombo()
        self._window_combo.setProperty("centerMenuText", True)
        self._window_combo.setFont(_font(T.TYPE_CONTROL))
        self._window_combo.setFixedSize(138, 32)
        self._window_combo.setStyleSheet(
            f'QComboBox{{background:{T.C_SURFACE};color:{T.C_TEXT2};border:1px solid transparent;border-radius:8px;padding:4px 8px;}}'
            f'QComboBox:hover{{background:{T.BRAND_SOFT};}}QComboBox:focus{{border-color:{T.CONTROL_FOCUS};}}'
            'QComboBox::drop-down{border:none;width:23px;}QComboBox::down-arrow{image:none;}'
            f'QComboBox QAbstractItemView{{background:{T.C_CARD};color:{T.C_TEXT};selection-background-color:{T.BRAND_SOFT};}}')
        self._window_combo.currentIndexChanged.connect(self._change_window)
        trend_heading.addWidget(self._window_combo)
        self._stats_button = _button()
        self._stats_button.setMinimumHeight(30)
        self._stats_button.clicked.connect(self.statisticsRequested.emit)
        trend_heading.addWidget(self._stats_button)
        recent_layout.addLayout(trend_heading)
        self._trend_caption = _label(T.TYPE_CAPTION, T.C_TEXT2)
        recent_layout.addWidget(self._trend_caption)
        self.trend = TrendChart()
        self.trend.setMinimumHeight(72)
        self.trend.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        recent_layout.addWidget(self.trend, 1)
        root.addWidget(recent, 2)

        self._reserve_language_slots()
        self.retranslate()

    def _reserve_language_slots(self):
        """Reserve both translations once, before any visible layout is drawn."""
        heights = {
            self._page_title: 35,
            self._camera_title: 34,
            self._status_lbl: 34,
            self._message_body: 36,
            self._trend_title: 30,
            self._frequency_value: 30,
            self._frequency_unit: 30,
            self._trend_caption: 20,
            self._preview_hidden_title: 24,
            self._preview_hidden_text: 38,
        }
        for label, height in heights.items():
            label.setFixedHeight(height)
        self._message_body.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        for button in (self._pause_button, self._sound_button):
            button.setFixedHeight(36)
        self._preview_button.setFixedHeight(32)
        self._stats_button.setFixedHeight(32)

        def reserve(widget, texts, padding=0):
            metrics = widget.fontMetrics()
            widget.setFixedWidth(max(metrics.horizontalAdvance(text) for text in texts) + padding)

        reserve(self._page_title, ("监测", "Monitor"), 2)
        reserve(self._camera_title, ("实时画面", "Live camera"), 2)
        reserve(self._trend_title, ("眨眼节律", "Blink rhythm"), 2)
        reserve(self._frequency_unit, ("次/分 · 均值", "/min · avg"), 2)
        reserve(self._frequency_value, ("999.9", "—"), 2)
        reserve(self._preview_button, ("隐藏预览", "显示预览", "Hide", "Show"), 24)
        reserve(self._pause_button, ("恢复提醒", "暂停提醒", "Resume alerts", "Pause alerts"), 24)
        reserve(self._sound_button, ("声音：开", "声音：关", "声音不可用", "Sound: on", "Sound: off", "Sound unavailable"), 24)
        for button in (self._pause_button, self._sound_button):
            button.setMinimumWidth(0)
            button.setMaximumWidth(16777215)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        reserve(self._stats_button, ("更多统计", "More statistics"), 24)
        self._pause_button.setFixedSize(128, 32)
        self._pause_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def resetSession(self):
        self._last_state = None
        self._side_view = False
        self._center_since = None
        self._error = None
        self._alert_error = None
        self._alert_counts = [0, 0, 0]
        self._live_samples = []
        self._history_key = None
        self.trend.setData([])
        self._refresh_trend_caption()

    def clear_camera_warning(self):
        if self.camera_preference_failed:
            self.camera_preference_failed = False
            self._render_state()

    def setCameraState(self, state):
        self._camera_state = state
        if state != "running":
            self._diagnostics_enabled = False
        if state != "error":
            self._error = None
        # The sidebar can be connected after MonitorScreen's first render.
        self._status_key = None
        if state != "running":
            self.camera.setFrame(None)
        self._refresh_controls()
        self._render_state()

    def _toggle_diagnostics(self):
        if not self.isVisible() or self._camera_state != "running" or not self._preview_visible:
            return
        if self._diagnostics is None:
            self._diagnostics = EyeDiagnostics(self.tips.height())
            self.tips.parentWidget().layout().addWidget(self._diagnostics)
        self._diagnostics_enabled = not self._diagnostics_enabled
        self._sync_diagnostics()

    def _sync_diagnostics(self):
        if self._diagnostics is None:
            return
        show = (self._diagnostics_enabled and self._preview_visible
                and self._camera_state == "running" and not self._error)
        self.tips.setVisible(not show)
        self._diagnostics.setVisible(show)
        if show:
            self._diagnostics.set_readings(self._last_state or {})

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_diagnostics()

    def _toggle_preview(self):
        if self._camera_state == "error":
            self.retryCamera.emit()
            return
        self.setPreviewVisible(not self._preview_visible)
        self.previewToggled.emit(self._preview_visible)

    def _toggle_pause(self):
        self.setPaused(not self._paused)
        self.pauseToggled.emit(self._paused)

    def _toggle_sound(self, enabled):
        self.setSoundEnabled(enabled)
        self.soundToggled.emit(self._sound_enabled)

    def _change_window(self):
        self.trend.setWindow(self._window_combo.currentData())
        self._refresh_trend_caption()
        self._render_state()

    def setPaused(self, paused):
        self._paused = bool(paused)
        self._refresh_controls()
        self._render_state()

    def setPreviewVisible(self, visible):
        self._preview_visible = bool(visible)
        self._refresh_controls()

    def setSoundEnabled(self, enabled):
        self._sound_enabled = bool(enabled)
        self._sound_button.setChecked(self._sound_enabled)
        self._refresh_controls()

    def setError(self, message):
        self._error = str(message)
        self.camera.setError(self._error_message(message) if self._error.startswith("camera:") else message)
        self._refresh_controls()
        self._render_state()

    def setAlertError(self, message):
        # Audio initialization failures persist while camera updates continue.
        self._alert_error = str(message)
        self._refresh_controls()
        self._render_state()

    def on_alert_triggered(self, level):
        if not self._paused and 0 <= level < 3:
            self._alert_counts[level] += 1

    def update_state(self, state):
        self._camera_state = "running"
        self._last_state = dict(state)
        self._error = None
        if "paused" in state and bool(state["paused"]) != self._paused:
            self._paused = bool(state["paused"])
            self._refresh_controls()
        if "minute_history" in state:
            counts = tuple(state.get("minute_history") or ())
            exposure = tuple(state.get("minute_valid_seconds") or ())
            if self._history_key != (counts, exposure):
                self._history_key = counts, exposure
                self._live_samples = [
                    (float(count), seconds) if count is not None and i < len(exposure)
                    and (seconds := normalized_exposure(float(exposure[i]))) >= MIN_VALID_SECONDS else None
                    for i, count in enumerate(counts)
                ]
                self.trend.setData([frequency(*item) if item is not None else None for item in self._live_samples])
                self._refresh_trend_caption()
        self._render_state()

    def _refresh_trend_caption(self):
        window = self.trend.windowMinutes()
        available = [item for item in self._live_samples[-window:] if item is not None]
        duration = sum(item[1] for item in available)
        rate = sum(item[0] for item in available) * 60 / duration if duration else None
        self._frequency_value.setText(rate_label(rate) if rate is not None else '—')
        self._frequency_unit.setVisible(bool(available))
        self._frequency_value.setVisible(bool(available))
        caption = _tr(f"最近 {window} 分钟 · 每格 1 分钟", f"Last {window} minutes · 1 minute per tile")
        if window == 60:
            caption += _tr(" · 上排为前 30 分钟", " · First 30 minutes on top")
        self._trend_caption.setText(caption)

    def _refresh_controls(self):
        self._sync_diagnostics()
        running = self._camera_state == "running"
        self._pause_button.setEnabled(running)
        failed = self._camera_state == "error"
        self._preview_button.setEnabled(running or failed)
        self._camera_stack.setCurrentIndex(0 if running and self._preview_visible else 1)
        self._preview_hidden_title.setText(_tr("预览已隐藏", "Preview hidden") if running else _tr("准备开始监测", "Ready to monitor"))
        self._preview_hidden_text.setText(_tr("隐藏画面不会停止检测。", "Hiding the image does not stop detection.") if running else _tr("点击右上角的摄像头图标开始。", "Use the camera button above to begin."))
        if self._camera_state in ("starting", "stopping"):
            self._preview_hidden_title.setText(_tr("正在连接…", "Connecting…") if self._camera_state == "starting" else _tr("正在关闭…", "Stopping…"))
            self._preview_hidden_text.setText(_tr("请稍候。", "Please wait."))
        if failed:
            title, hint, _ = self._camera_failure()
            self._preview_hidden_title.setText(title)
            self._preview_hidden_text.setText(hint)
        self._preview_button.setText(_tr("重试", "Retry") if failed else
                                     _tr("隐藏预览", "Hide") if self._preview_visible else _tr("显示预览", "Show"))
        self._pause_button.setText(_tr("恢复提醒", "Resume alerts") if self._paused else _tr("暂停提醒", "Pause alerts"))
        sound_label = _tr("声音：开", "Sound: on") if self._sound_enabled else _tr("声音：关", "Sound: off")
        if self._alert_error:
            sound_label = _tr("声音：故障", "Sound: error")
        self._sound_button.setText("")
        self._sound_button.setIcon(icon("sound" if self._sound_enabled and not self._alert_error else "sound_off", 18))
        self._sound_button.setIconSize(QSize(18, 18))
        self._sound_button.setEnabled(not self._alert_error)
        self._preview_button.setAccessibleDescription(_tr("重新连接摄像头", "Reconnect camera") if failed else
                                                     _tr("仅隐藏画面，摄像头检测继续运行。", "Hide the image only. Camera detection keeps running."))
        self._pause_button.setAccessibleDescription(_tr("暂停声音和界面提醒，检测与计数继续。", "Pause sound and visual alerts. Detection and counts continue."))
        self._sound_button.setAccessibleName(sound_label)
        self._sound_button.setAccessibleDescription(self._alert_error or "")

    def _camera_failure(self):
        if self._error == "camera:missing":
            return (_tr("未检测到摄像头", "No camera detected"),
                    _tr("连接摄像头后，点击重试。", "Connect a camera, then select Retry."),
                    _tr("Windows 未找到视频设备。请检查连接或设备管理器。", "Windows found no video device. Check the connection or Device Manager."))
        if self._error == "camera:denied":
            return (_tr("摄像头访问受限", "Camera access blocked"),
                    _tr("允许桌面应用访问后，点击重试。", "Allow desktop camera access, then select Retry."),
                    _tr("请在 Windows 设置的「隐私和安全性 → 相机」中检查权限。", "Check camera permissions in Windows Settings under Privacy & security → Camera."))
        if self._error == "camera:no-frame":
            return (_tr("未收到摄像头画面", "No video received"),
                    _tr("确认摄像头能正常出图后，点击重试。", "Check the camera feed, then select Retry."),
                    _tr("设备已连接，但没有返回有效画面。请尝试降低分辨率。", "The camera opened but sent no video. Try a lower resolution."))
        if self._error == "camera:disconnected":
            return (_tr("摄像头画面中断", "Video interrupted"),
                    _tr("重新连接后，点击重试。", "Reconnect the camera, then select Retry."),
                    _tr("监测已停止。请检查摄像头连接或退出占用设备的应用。", "Monitoring stopped. Check the camera or close apps using it."))
        if self._error and any(k in self._error.lower() for k in ("detector", "mediapipe", "检测器")):
            return (_tr("识别未能启动", "Detection unavailable"),
                    _tr("点击重试，或重新启动应用。", "Select Retry or restart Dryless."),
                    _tr("请检查识别模型和程序文件是否完整。", "Check the model and application files."))
        return (_tr("无法连接摄像头", "Camera unavailable"),
                _tr("检查设备后，点击重试。", "Check your camera, then select Retry."),
                _tr("请检查设备连接、系统权限或退出占用摄像头的应用。", "Check the connection, camera permissions, or other apps using it."))

    def _error_message(self, message, audio=False):
        """Keep a readable reason in the status area and the full error in its accessible description."""
        text = " ".join(str(message).split())
        lower = text.lower()
        if not audio and (lower.startswith("camera:") or "detector" in lower or "检测器" in lower):
            return self._camera_failure()[2]
        if any(word in lower for word in ("permission", "access denied", "权限", "denied")):
            return _tr("无法访问设备，请在系统设置中允许摄像头或音频权限。", "Device access is blocked. Allow camera or audio access in system settings.")
        if audio:
            return _tr("无法播放提醒声音，请检查音频设备。界面提醒仍可用。", "Audio is unavailable. Check your sound device; visual alerts still work.")
        if any(word in lower for word in ("camera", "摄像头", "video capture", "videocapture")):
            return _tr("无法连接摄像头，请检查连接，或关闭占用摄像头的应用。", "Camera unavailable. Check its connection or close other apps using it.")
        if any(word in lower for word in ("detector", "mediapipe", "检测器", "初始化")):
            return _tr("眨眼识别未能启动，请重新打开应用后重试。", "Blink detection could not start. Reopen the app to try again.")
        # Unknown errors retain their concrete reason; wrapping and elision stay in two lines.
        metrics = self._message_body.fontMetrics()
        return metrics.elidedText(text, Qt.TextElideMode.ElideRight,
                                  max(240, self._message_body.width() * 2 - 30))

    def _render_state(self):
        state = self._last_state or {}
        running = self._camera_state == "running" and not self._error
        observed = _eye_state(state)
        eyes = state.get("display_eye_state", observed)
        presence = state.get("presence")
        # A short closure keeps the normal status and rate visible, without a cue.
        ready = running and eyes in ("open", "closed", "opening", "resting")
        # The gaze detector needs fresh iris samples after a blink. A single
        # unconfirmed frame on reopening should not flash the forward label.
        # Only consecutive open readings can establish a return to center.
        if not ready or presence is None or eyes == "resting":
            self._side_view = False
            self._center_since = None
        elif observed != "open":
            self._center_since = None
        elif presence == "face" and state.get("side_view"):
            self._side_view = True
            self._center_since = None
        elif self._side_view:
            stamp = state.get("sample_time")
            if stamp is None or presence != "face":
                self._side_view = False
                self._center_since = None
            elif self._center_since is None or stamp < self._center_since:
                self._center_since = stamp
            elif stamp - self._center_since >= .18:
                self._side_view = False
                self._center_since = None
        micro_active = running and bool(state.get("microbreak_active")) and not self._paused
        can_alert = running and observed == "open" and not self._paused and not micro_active
        level = max(-1, min(2, int(state.get("alert_level", -1)))) if can_alert else -1
        if self._camera_state == "stopping":
            status_key, status = "waiting", _tr("正在关闭摄像头", "Stopping camera")
            body = _tr("正在释放设备，画面与提醒已停止。", "Releasing the device. Preview and reminders have stopped.")
        elif self._error or self._camera_state == "error":
            status_key, status = "error", _tr("监测已停止", "Monitoring stopped")
            body = self._error_message(self._error or "camera")
        elif self._camera_state == "off":
            status_key, status = "off", _tr("摄像头已关闭", "Camera is off")
            if self.camera_preference_failed:
                body = _tr("关闭状态未能保存，下次启动可能自动开启摄像头。",
                           "Could not save this choice. The camera may start next time.")
            elif not config.SAVE_HISTORY:
                body = _tr("可开启摄像头实时监测，不保存历史。", "Start live tracking without saving history.")
            else:
                body = (_tr("本次已结束。开启摄像头可开始新的记录。", "Session ended. Start the camera for a new session.")
                        if self._last_state else _tr("开启摄像头后，开始检测与记录。", "Start the camera to begin tracking and recording."))
        elif self._camera_state == "starting" or self._last_state is None:
            status_key, status = "waiting", _tr("正在连接摄像头", "Connecting camera")
            body = _tr("检测就绪后开始记录眨眼。", "Blink recording starts when detection is ready.")
        elif self._paused:
            status_key, status = "paused", _tr("提醒已暂停", "Alerts paused")
            body = _tr("检测到的眨眼仍会记录。", "Detected blinks are still recorded.")
        elif micro_active:
            status_key, status = "detected", _tr("该起来活动一下了", "Time to move")
            body = _tr(f"已连续在场 {PRESENCE_MINUTES} 分钟，起来活动一下吧。", f"You’ve been here for {PRESENCE_MINUTES} minutes. Take a short walk.")
        elif not ready and presence == "person":
            status_key, status = "waiting", _tr("在场，未见正脸", "Present, no clear face")
            body = _tr("已检测到有人在场，识别到人脸后自动恢复眨眼监测。",
                       "Blink tracking resumes when your face is in view.")
        elif not ready and presence == "away":
            status_key, status = "no_face", _tr("未检测到人", "No person detected")
            body = _tr("回到画面中后，眨眼监测会自动恢复。", "Blink tracking resumes when you return to view.")
        elif not ready and presence == "checking":
            status_key, status = "waiting", _tr("正在确认在场状态", "Checking presence")
            body = _tr("识别到人脸后，自动继续记录眨眼。", "Blink tracking resumes when your face is in view.")
        elif eyes == "absent" and presence is None:
            status_key, status = "no_face", _tr("未识别到人脸", "No face detected")
            body = _tr("请正对摄像头，识别人脸后继续监测。", "Face the camera to resume monitoring.")
        elif eyes == "calibrating":
            status_key, status = "waiting", _tr("正在校准", "Calibrating")
            body = _tr("请自然睁眼，轻眨一次。", "Open your eyes naturally and blink once.")
        elif not ready and presence is not None:
            status_key, status = "waiting", _tr("等待恢复", "Waiting to resume")
            body = _tr("识别稳定后，自动继续记录眨眼。", "Blink tracking will resume automatically.")
        elif not ready:
            status_key, status = "waiting", _tr("暂时看不清眼睛", "Eyes not in clear view")
            body = _tr("看清双眼后会自动继续记录。", "Blink tracking will resume when both eyes are visible.")
        elif eyes == "resting":
            status_key = "detected"
            status = _tr("双眼已闭合", "Eyes closed") if presence is not None else _tr("闭眼休息中", "Resting")
            body = _tr("闭眼时不会提醒眨眼，睁眼后重新计时。", "No blink reminders while your eyes are closed. The timer restarts when you open them.")
        elif level >= 0:
            status_key, status = f"alert_{level}", _tr("记得眨一下眼", "Time for a blink")
            seconds = max(0., float(state.get("no_blink", 0)))
            elapsed = f"{seconds:.1f}".rjust(4, "\u2007")
            body = _tr(f"已睁眼 {elapsed} 秒，轻轻眨一下吧。", f"Eyes open for {elapsed} seconds. Try a gentle blink.")
        else:
            status_key = "detected"
            status = _tr("侧视监测中", "Side-view monitoring") if self._side_view else _tr("监测中", "Monitoring")
            if self._alert_error:
                body = self._error_message(self._alert_error, audio=True)
            elif self.camera_preference_failed:
                body = _tr("摄像头已开启，启动偏好未能保存。", "Camera on. Could not save your startup preference.")
            elif not config.SAVE_HISTORY:
                body = _tr("正在实时监测，不保存历史。", "Live tracking. History saving is off.")
            else:
                body = _tr("已识别人脸，正在记录眨眼。", "Face detected. Blink recording is active.")

        changed = getattr(self, "_status_key", None) != status_key or self._status_lbl.text() != status
        self._status_key = status_key
        if changed:
            self._status_lbl.setText(status)
            self._status_dot.setState(status_key)
            self._status_lbl.setStyleSheet(f"color:{state_color(status_key).name()};background:transparent;border:none;")
            self.tips.setAlertActive(level >= 0 or micro_active)
        if self._message_body.text() != body:
            self._message_body.setText(body)
        # Different device errors can have the same short, translated message.
        details = "\n".join(body if message.startswith("camera:") else message
                             for message in (self._error, self._alert_error) if message)
        if self._message_body.accessibleDescription() != details:
            self._message_body.setAccessibleDescription(details)
        self.metrics.setState(state, ready, running, self._paused, status)
        if self._diagnostics_enabled and self._diagnostics.isVisible() and not self.window().isMinimized():
            self._diagnostics.set_readings(state)
        if changed:
            self.statusChanged.emit(status_key, status)

    def retranslate(self):
        self._page_title.setText(_tr("监测", "Monitor"))
        self._camera_title.setText(_tr("实时画面", "Live camera"))
        self._preview_hidden_title.setText(_tr("预览已隐藏", "Preview hidden"))
        self._preview_hidden_text.setText(_tr("隐藏画面不会停止检测。", "Hiding the image does not stop detection."))
        self._stats_button.setText(_tr("更多统计", "More statistics"))
        self._trend_title.setText(_tr("眨眼节律", "Blink rhythm"))
        self._frequency_unit.setText(_tr("次/分 · 均值", "/min · avg"))
        self._frequency_value.setAccessibleDescription(_tr("按图中时间窗口加权；单分钟有效识别不足30秒时留空。", "Weighted over the chart window. Minutes with under 30 seconds of valid tracking are left blank."))
        selected = self._window_combo.currentData()
        self._window_combo.blockSignals(True)
        self._window_combo.clear()
        for text, value in [(_tr("自动窗口", "Auto window"), None), (_tr("15 分钟", "15 minutes"), 15), (_tr("30 分钟", "30 minutes"), 30), (_tr("60 分钟", "60 minutes"), 60)]:
            self._window_combo.addItem(text, value)
        self._window_combo.setCurrentIndex(max(0, self._window_combo.findData(selected)))
        self._window_combo.blockSignals(False)
        self._window_combo.setAccessibleName(_tr("趋势时间窗口", "Trend time window"))
        self.tips.retranslate()
        self._refresh_controls()
        self._refresh_trend_caption()
        self._render_state()
        self.trend.setAccessibleName(_tr("近期完整分钟眨眼趋势", "Recent completed-minute blink trend"))
        self.trend.setAccessibleDescription(_tr("左右方向键查看各分钟数值。", "Use left and right arrows to inspect minute values."))
        self.trend._show_value(-1)
        self.trend.update()
