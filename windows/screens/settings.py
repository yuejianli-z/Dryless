"""Compact native settings with a live reminder-rule summary."""
import math

from PyQt6.QtCore import Qt, QRectF, QSize, QPointF, pyqtSignal
from PyQt6.QtGui import QFont, QPainter, QColor, QPen, QKeySequence, QPainterPath
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QPushButton,
    QLineEdit, QSpinBox, QDoubleSpinBox, QAbstractSpinBox, QCheckBox, QSizePolicy, QStackedWidget,
)

import config
import theme as T
from config import save_config
from version import VERSION
from project_links import open_project, open_issues
from widgets import Card
from widgets.update_row import UpdateRow
from widgets.soft_icon import SoftIcon, icon


class _CaretEditor(QLineEdit):
    """A numeric editor with a caret and no text-selection rendering."""
    def selectAll(self):
        self.deselect()

    def paintEvent(self, event):
        self.deselect()
        super().paintEvent(event)

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        self.deselect()

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.deselect()

    def mouseDoubleClickEvent(self, event):
        super().mouseDoubleClickEvent(event)
        self.deselect()


class _StepInteraction:
    """Numeric editing uses a caret; stepping never leaves selected text."""
    def validate(self, text, position):
        from PyQt6.QtGui import QValidator
        import re
        result = super().validate(text, position)
        if result[0] == QValidator.State.Invalid:
            candidate = text
            if self.suffix() and candidate.endswith(self.suffix()):
                candidate = candidate[:-len(self.suffix())]
            candidate = candidate.strip()
            pattern = r"[+-]?\d*(?:\.\d{0,2})?" if isinstance(self, QDoubleSpinBox) else r"[+-]?\d*"
            if re.fullmatch(pattern, candidate):
                # Permit temporary out-of-range text while deleting/retyping.
                # The spinbox applies its range when the edit is committed.
                return QValidator.State.Intermediate, text, position
        return result

    def stepBy(self, steps):
        super().stepBy(steps)
        self.lineEdit().deselect()

    def keyPressEvent(self, event):
        special = self.specialValueText()
        if special and self.lineEdit().text() == special and (
            event.text().isdigit() or event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
            or event.matches(QKeySequence.StandardKey.Paste)
        ):
            self.clear()
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.lineEdit().deselect()


class _IntegerInput(_StepInteraction, QSpinBox):
    pass


class _DecimalInput(_StepInteraction, QDoubleSpinBox):
    pass


def _tr(zh, en):
    return zh if getattr(config, "LANGUAGE", "en") == "zh" else en


def _font(size, weight=400):
    font = T.ui_font()
    font.setFamilies([T.FONT_UI] + T.FONT_FB)
    font.setPixelSize(size)
    font.setWeight({
        400: QFont.Weight.Normal, 500: QFont.Weight.Medium,
        600: QFont.Weight.DemiBold, 700: QFont.Weight.Bold,
    }.get(weight, QFont.Weight.Normal))
    return font


def _label(text="", size=T.TYPE_BODY, color=None, weight=400, wrap=False):
    label = QLabel(text)
    label.setFont(_font(size, weight))
    # Reserve the CJK/Latin line envelope, independent of the selected text.
    label.setFixedHeight(math.ceil(size * 1.5))
    label.setStyleSheet(
        f"color:{color or T.C_TEXT}; background:transparent; border:none;"
    )
    label.setWordWrap(wrap)
    if wrap:
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    return label



def _segments():
    group = QFrame()
    group.setObjectName("SettingsSegments")
    group.setStyleSheet(
        f"QFrame#SettingsSegments{{background:{T.C_SURFACE};border:none;border-radius:11px;}}")
    row = QHBoxLayout(group)
    row.setContentsMargins(3, 3, 3, 3)
    row.setSpacing(2)
    return group, row



class _SoundChoice(QPushButton):
    # Peak envelopes of the bundled alert0.wav files in nine equal windows.
    # Precomputed so opening Settings does not read or decode any audio.
    _peaks = {
        "polite": (10, 6, 16, 6, 13, 6, 3, 2, 2),
        "sharp": (15, 16, 14, 16, 16, 15, 12, 10, 8),
        "original": (16, 12, 9, 7, 5, 4, 3, 2, 2),
        "blip": (16, 12, 5, 2, 2, 2, 2, 2, 2),
    }

    def __init__(self, key):
        super().__init__()
        self._heights = self._peaks[key]
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(46)
        self.setStyleSheet(
            f"QPushButton{{background:{T.C_SURFACE};color:{T.C_TEXT};border:1px solid transparent;"
            f"border-radius:10px;font-size:{T.TYPE_CONTROL}px;font-weight:500;}}"
            f"QPushButton:hover{{background:{T.S_HOVER};}}"
            f"QPushButton:checked{{background:{T.BRAND_SOFT};color:{T.BRAND};font-weight:600;}}"
            f"QPushButton:pressed{{background:{T.S_ACTIVE};}}"
            f"QPushButton:focus{{border-color:{T.CONTROL_FOCUS};}}")

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor(T.BRAND if self.isChecked() else T.C_TEXT2)
        if not self.isChecked():
            ink.setAlpha(158)
        y = self.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        for index, height in enumerate(self._heights):
            p.drawRoundedRect(QRectF(16 + index * 3, y - height / 2, 1.8, height), .9, .9)
        if self.isChecked():
            p.setPen(QPen(ink, 1.8, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            x = self.width() - 22
            p.drawPolyline(QPointF(x - 5, y), QPointF(x - 1.5, y + 3.5), QPointF(x + 5, y - 4))


class _RhythmTrack(QWidget):
    """Three equal intervals. Only an active audition gets a highlighted stop."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(24)
        self._playing = None

    def setPlaying(self, stage):
        if self._playing != stage:
            self._playing = stage
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        y = self.height() / 2
        step = self.width() / 3
        p.setBrush(QColor(T.CONTROL_BORDER))
        p.drawRect(QRectF(step / 2, y - 1, step * 2, 2))
        for i in range(3):
            point = QPointF((i + .5) * step, y)
            active = i == self._playing
            p.setBrush(QColor(T.BRAND_SOFT if active else T.C_CARD))
            p.drawEllipse(point, 12, 12)
            p.setBrush(QColor(T.BRAND))
            radius = 6 if active else 3 + i
            p.drawEllipse(point, radius, radius)


class _PlayButton(QPushButton):
    def __init__(self):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(134, 36)
        self.setStyleSheet(
            f"QPushButton{{background:{T.BRAND_SOFT};color:{T.BRAND};border:1px solid transparent;"
            f"border-radius:{T.R_SM}px;padding-left:18px;font-size:{T.TYPE_CONTROL}px;font-weight:500;}}"
            f"QPushButton:hover{{background:{T.S_ACTIVE};}}"
            f"QPushButton:pressed{{background:{T.CONTROL_BORDER};}}"
            f"QPushButton:focus{{border-color:{T.CONTROL_FOCUS};}}")

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.BRAND))
        x = (self.width() - self.fontMetrics().horizontalAdvance(self.text()) - 18) / 2
        y = self.height() / 2
        if self.isChecked():
            p.drawRoundedRect(QRectF(x, y - 4.5, 9, 9), 1.6, 1.6)
        else:
            arrow = QPainterPath(QPointF(x, y - 5.5))
            arrow.lineTo(x + 9, y)
            arrow.lineTo(x, y + 5.5)
            arrow.closeSubpath()
            p.drawPath(arrow)


class _Switch(QCheckBox):
    """A painted switch retaining native checkbox keyboard/accessibility behavior."""

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setFixedSize(40, 26)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if not self.isEnabled():
            painter.setOpacity(.45)
        painter.setBrush(QColor(T.BRAND if self.isChecked() else T.CONTROL_BORDER))
        painter.drawRoundedRect(QRectF(0, 3, 40, 20), 10, 10)
        painter.setBrush(QColor(T.SWITCH_KNOB if self.isChecked() or not T.DARK else T.C_TEXT))
        painter.drawEllipse(QRectF(22 if self.isChecked() else 2, 5, 16, 16))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(T.BRAND_MID), 1))
            painter.drawRoundedRect(QRectF(0.5, 0.5, 39, 25), 11, 11)


class SettingsScreen(QWidget):
    soundPreviewFailed = pyqtSignal(str)
    previewStage = pyqtSignal(int, int)
    previewFinished = pyqtSignal(int)
    soundToggled = pyqtSignal(bool)
    languageChanged = pyqtSignal()
    themeChanged = pyqtSignal(str)
    cameraPolicySaved = pyqtSignal()
    historyChanged = pyqtSignal()
    historyCleared = pyqtSignal(float)
    maintenanceFailed = pyqtSignal(bool)
    offlineChanged = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._copy = []
        self._steppers = []
        self._preview_token = None
        self._preview_sequence = False
        self._preview_stage = 0
        self._preview_error = False
        self._res = f"{config.CAMERA_WIDTH}×{config.CAMERA_HEIGHT}"
        self._advanced_open = False
        self._sample_interval_ms = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)
        self.page_header = QWidget(self)
        self.page_header.setFixedHeight(36)
        heading = QHBoxLayout(self.page_header)
        heading.setContentsMargins(0, 0, 0, 0)
        heading.setSpacing(10)
        heading.addWidget(SoftIcon("settings", size=26, glyph_size=15), alignment=Qt.AlignmentFlag.AlignVCenter)
        title = _label(size=24, weight=600)
        self._bind(title, "设置", "Settings")
        heading.addWidget(title)
        heading.addStretch(1)
        self._local_note = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._bind(self._local_note, "更改自动保存", "Changes saved automatically")
        self._local_note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        heading.addWidget(self._local_note, alignment=Qt.AlignmentFlag.AlignVCenter)

        tab_bar, tab_layout = _segments()
        tab_layout.setContentsMargins(4, 4, 4, 4)
        self._tabs = []
        self._tab_stack = QStackedWidget()
        self._tab_stack.setStyleSheet("QStackedWidget{background:transparent;border:none;}")
        for index, (zh, en) in enumerate((("提醒", "Reminders"), ("通用", "General"), ("高级检测", "Advanced detection"),
                                          ("启动与隐私", "Startup && privacy"))):
            button = self._button(checkable=True)
            button.setFixedHeight(36)
            button.setIcon(icon(("bell", "camera", "settings", "shield")[index], size=16))
            button.setIconSize(QSize(16, 16))
            self._bind(button, zh, en, fixed_width=False)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setMinimumWidth(0)
            button.clicked.connect(lambda _checked=False, i=index: self._show_tab(i))
            self._tabs.append(button)
            tab_layout.addWidget(button, 1)
        root.addWidget(tab_bar)
        self._form_card = Card(padding=(24, 22, 24, 22))
        self._form_card.setObjectName("SettingsForm")
        self._form_card.setStyleSheet(
            f"QFrame#SettingsForm{{background:{T.C_CARD};border:none;"
            f"border-radius:{T.R_CARD}px;}}"
        )
        self._form_card.layout().addWidget(self._tab_stack, 1)
        root.addWidget(self._form_card, 1)
        self._advanced_button = self._tabs[2]

        reminders = QWidget()
        reminder_layout = QVBoxLayout(reminders)
        reminder_layout.setContentsMargins(0, 0, 0, 0)
        reminder_layout.setSpacing(16)
        self._wait = self._int_input(config.NO_BLINK_ALERT_SEC, 5, 60)
        self._setting_row(reminder_layout, "首次提醒", "First reminder",
                          "持续睁眼多久后开始提醒", "Time with eyes open before the first reminder", self._wait)
        self._divider(reminder_layout)
        self._interval = self._int_input(config.ALERT_INTERVAL_SEC, 3, 30)
        self._setting_row(reminder_layout, "后续提醒间隔", "Repeat interval",
                          "仍未眨眼时，逐档加强提示", "Increase the level if no blink is detected", self._interval)
        self._divider(reminder_layout)
        self._sound = _Switch(getattr(config, "SOUND_ENABLED", True))
        self._summary_sound = self._setting_row(
            reminder_layout, "声音提醒", "Reminder sounds", "", "", self._sound)
        # One persistent sound family; preview buttons below play its three levels.
        self._theme_buttons = {}
        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        for key, zh, en in (("polite", "Polite", "Polite"), ("sharp", "Sharp", "Sharp"), ("original", "Ding", "Ding"), ("blip", "Blip", "Blip")):
            button = _SoundChoice(key)
            self._bind(button, zh, en, fixed_width=False)
            button.setMinimumWidth(0)
            button.setMaximumWidth(16777215)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda checked=False, value=key: self._select_sound(value))
            self._theme_buttons[key] = button
            theme_row.addWidget(button, 1)
        reminder_layout.addLayout(theme_row)
        self.soundPreviewFailed.connect(self._preview_failed)
        audio_row = QHBoxLayout()
        audio_row.setSpacing(6)
        self._audio_note = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2, wrap=True)
        self._bind(self._audio_note, "三档依次试听 · 档位间停顿 0.8 秒", "Three stages · 0.8 s between cues")
        audio_row.addWidget(self._audio_note, 1)
        self._preview_button = _PlayButton()
        self._preview_button.clicked.connect(self._toggle_preview)
        audio_row.addWidget(self._preview_button)
        self.previewStage.connect(self._preview_progress)
        self.previewFinished.connect(self._preview_finished)
        reminder_layout.addLayout(audio_row)
        self._divider(reminder_layout)
        rule_title = _label(size=T.TYPE_SECTION, weight=600)
        self._bind(rule_title, "提醒节奏", "Reminder rhythm")
        rhythm = QVBoxLayout()
        rhythm.setSpacing(4)
        rhythm.addWidget(rule_title)
        self._summary = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2, wrap=True)
        rhythm.addWidget(self._summary)
        reminder_layout.addLayout(rhythm)
        self._track = _RhythmTrack()
        timings, names = QHBoxLayout(), QHBoxLayout()
        timings.setSpacing(0)
        names.setSpacing(0)
        self._stage_names, self._stage_times = [], []
        for level in range(3):
            name = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
            timing = _label(size=20, weight=600)
            for row, label in ((timings, timing), (names, name)):
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                row.addWidget(label, 1)
            self._stage_names.append(name)
            self._stage_times.append(timing)
        sequence = QVBoxLayout()
        sequence.setSpacing(4)
        sequence.addLayout(timings)
        sequence.addWidget(self._track)
        sequence.addLayout(names)
        reminder_layout.addLayout(sequence)
        reminder_layout.addStretch(1)
        self._tab_stack.addWidget(reminders)

        device = QWidget()
        device_layout = QVBoxLayout(device)
        device_layout.setContentsMargins(0, 0, 0, 0)
        device_layout.setSpacing(15)
        resolution_choices, resolution_row = _segments()
        self._res_buttons = {}
        resolutions = ["640×480", "1280×720", "1920×1080"]
        if self._res not in resolutions:
            resolutions.append(self._res)
        for resolution in resolutions:
            button = self._button(resolution, checkable=True)
            button.clicked.connect(lambda checked=False, r=resolution: self._set_res(r))
            self._res_buttons[resolution] = button
            button.setFixedWidth(110)
            resolution_row.addWidget(button)
        self._setting_row(device_layout, "摄像头分辨率", "Camera resolution",
                          "下次开启摄像头时生效", "Applies next time you start the camera", resolution_choices)
        self._restart = _label()
        self._restart.setParent(self)
        self._restart.hide()
        self._divider(device_layout)
        language_choices, language_row = _segments()
        self._lang_buttons = {}
        for language, name in (("zh", "简体中文"), ("en", "English")):
            button = self._button(name, checkable=True)
            button.setFixedWidth(166)
            button.clicked.connect(lambda checked=False, c=language: self._set_language(c))
            self._lang_buttons[language] = button
            language_row.addWidget(button)
        self._setting_row(device_layout, "界面语言", "Interface language",
                          "选择后立即切换", "Changes apply immediately", language_choices)
        self._divider(device_layout)
        appearance_choices, appearance_row = _segments()
        self._appearance_buttons = {}
        for mode, zh, en in (("system", "跟随系统", "System"), ("light", "浅色", "Light"), ("dark", "暖灰", "Warm gray")):
            button = self._button(checkable=True)
            button.setFixedWidth(110)
            self._bind(button, zh, en, fixed_width=False)
            button.clicked.connect(lambda checked=False, m=mode: self._choose_appearance(m))
            self._appearance_buttons[mode] = button
            appearance_row.addWidget(button)
        self._setting_row(device_layout, "外观", "Appearance",
                          "可随 Windows 自动切换", "Match Windows or choose a theme", appearance_choices)
        self._divider(device_layout)
        privacy = QVBoxLayout()
        privacy.setSpacing(4)
        privacy_title = _label(size=15, weight=600)
        self._bind(privacy_title, "只在本机处理", "Processed on this device")
        privacy.addWidget(privacy_title)
        privacy_note = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2, wrap=True)
        self._bind(privacy_note, "摄像头画面仅用于实时检测。可在“启动与隐私”中管理历史记录。",
                   "Video stays on this device. Manage history in Startup & privacy.")
        privacy.addWidget(privacy_note)
        device_layout.addLayout(privacy)
        self._divider(device_layout)
        self.updates = UpdateRow(_Switch())
        device_layout.addWidget(self.updates)
        device_layout.addStretch(1)
        self._divider(device_layout)
        self._about_panel = QFrame()
        self._about_panel.setObjectName("AboutDryless")
        self._about_panel.setStyleSheet(
            "QFrame#AboutDryless{background:transparent;border:none;}")
        about_layout = QVBoxLayout(self._about_panel)
        about_layout.setContentsMargins(0, 0, 0, 0)
        about_layout.setSpacing(4)
        about_heading = QHBoxLayout()
        about_title = _label("Dryless", size=15, weight=600)
        about_heading.addWidget(SoftIcon("brand_eye", size=26, glyph_size=22, tile=False))
        about_title.setFixedWidth(about_title.fontMetrics().horizontalAdvance("Dryless") + 3)
        about_heading.addWidget(about_title)
        self._version_label = _label("v" + VERSION, size=T.TYPE_CAPTION, color=T.C_TEXT2)
        about_heading.addWidget(self._version_label)
        about_heading.addStretch(1)
        about_layout.addLayout(about_heading)
        about_actions, actions = _segments()
        self._project_link = self._button()
        self._feedback_link = self._button()
        for button, zh, en, kind, callback in (
            (self._project_link, "项目主页", "Project on GitHub", "github", open_project),
            (self._feedback_link, "问题反馈", "Report an issue", "feedback", open_issues),
        ):
            self._bind(button, zh, en, fixed_width=False)
            button.setIcon(icon(kind, 16))
            button.setIconSize(QSize(16, 16))
            button.setFixedWidth(166)
            button.clicked.connect(lambda checked=False, action=callback: self._open_project_link(action))
            actions.addWidget(button)
        about_heading.addWidget(about_actions)
        self._link_error = _label(size=12, color=T.C_TEXT2)
        self._link_error.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        about_heading.insertWidget(3, self._link_error, 1)
        device_layout.addWidget(self._about_panel)
        self._tab_stack.addWidget(device)

        self._advanced_body = QWidget()
        advanced_layout = QVBoxLayout(self._advanced_body)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(18)
        advanced_note = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2, wrap=True)
        self._bind(advanced_note, "建议保留自动判断。若轻微眯眼也被计入，可设置最短时长或连续闭眼帧数。",
                   "Start with Auto. If squints count as blinks, set a minimum duration or a consecutive frame count.")
        advanced_layout.addWidget(advanced_note)
        self._sensitivity = _DecimalInput()
        self._sensitivity.setDecimals(2)
        self._sensitivity.setRange(min(0.4, float(config.BLINK_RATIO_THRESHOLD)), max(0.8, float(config.BLINK_RATIO_THRESHOLD)))
        self._sensitivity.setSingleStep(0.05)
        self._sensitivity.setValue(config.BLINK_RATIO_THRESHOLD)
        self._style_input(self._sensitivity)
        self._setting_row(advanced_layout, "闭眼比例阈值", "Eye-closure threshold",
                          "数值越低，眼睛需要闭得越深", "Lower values require your eyes to close further", self._sensitivity)
        self._divider(advanced_layout)
        self._min_closed = self._int_input(config.MIN_CLOSED_MS, 0, 300)
        self._min_closed.setSingleStep(10)
        self._closed_frames = self._int_input(config.MIN_CLOSED_FRAMES or 2, 1, 10)
        self._closure_fields = QStackedWidget()
        self._closure_fields.setFixedSize(134, 36)
        for widget in (self._min_closed, self._closed_frames):
            self._closure_fields.addWidget(self._stepper(widget))
        mode_row = QWidget()
        line = QHBoxLayout(mode_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        modes, options = _segments()
        self._closure_modes = []
        for index, (zh, en) in enumerate((("按时长", "Time"), ("按帧数", "Frames"))):
            button = self._button(checkable=True)
            button.setFixedWidth(84)
            self._bind(button, zh, en, fixed_width=False)
            button.clicked.connect(lambda checked, i=index: self._select_closure(i))
            options.addWidget(button)
            self._closure_modes.append(button)
        line.addWidget(modes)
        line.addWidget(self._closure_fields)
        self._min_closed_hint = self._setting_row(
            advanced_layout, "闭眼判定", "Closure rule", "", "", mode_row)
        self._select_closure(int(bool(config.MIN_CLOSED_FRAMES)), save=False)
        self._divider(advanced_layout)
        self._frames = self._int_input(config.PROCESS_EVERY_N_FRAMES, 1, 5)
        self._setting_row(advanced_layout, "检测帧间隔", "Frame interval",
                          "平时每隔多少帧检测一次，数值越小检测越密", "Lower values check more camera frames for blinks", self._frames)
        advanced_layout.addStretch(1)
        self._tab_stack.addWidget(self._advanced_body)
        from screens.preferences import PreferencesPage
        self.preferences = PreferencesPage(self)
        self._tab_stack.addWidget(self.preferences)
        self.offlineChanged.connect(self._sync_network)
        self._sync_network(config.OFFLINE_MODE)

        # Connect only after restoring values: opening settings never rewrites them.
        self._wait.valueChanged.connect(self._on_wait)
        self._interval.valueChanged.connect(self._on_interval)
        self._sound.toggled.connect(self._on_sound)
        self._sensitivity.valueChanged.connect(self._on_sensitivity)
        self._min_closed.valueChanged.connect(self._on_min_closed)
        self._closed_frames.valueChanged.connect(self._on_min_closed)
        self._frames.valueChanged.connect(self._on_frames)
        self._advanced_button.toggled.connect(self._toggle_advanced)
        self._show_tab(0)
        self.retranslate()

    def maybe_offer_autostart(self, window):
        self.preferences.offer_login(window)

    def _sync_network(self, offline):
        self._project_link.setEnabled(not offline)
        self._feedback_link.setEnabled(not offline)
        self._link_error.clear()
        self.updates.checker.network_policy_changed()
        self.updates.retranslate()

    def _show_tab(self, index):
        if index != 0:
            self._stop_preview()
        self._tab_stack.setCurrentIndex(index)
        if index == 3:
            self.preferences.sync()
        self._advanced_open = index == 2
        for tab_index, button in enumerate(self._tabs):
            blocked = button.blockSignals(True)
            button.setChecked(index == tab_index)
            button.blockSignals(blocked)


    def _fix_button_width(self, button, labels):
        """Measure both translations once; language changes never resize controls."""
        previous = button.text()
        button.ensurePolished()
        widths = []
        for label in labels:
            button.setText(label)
            widths.append(button.sizeHint().width())
        button.setText(previous)
        button.setFixedWidth(max(widths) + 2)

    def _bind(self, widget, zh, en, fixed_width=True):
        self._copy.append((widget, zh, en))
        widget.setText(_tr(zh, en))
        if isinstance(widget, QPushButton) and fixed_width:
            self._fix_button_width(widget, (zh, en))
        elif isinstance(widget, QLabel) and not widget.wordWrap():
            width = max(widget.fontMetrics().horizontalAdvance(value) for value in (zh, en))
            widget.setFixedWidth(width + 2)

    def _button(self, text="", checkable=False):
        button = QPushButton(text)
        button.setCheckable(checkable)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setStyleSheet(T.segment_style())
        button.setFixedHeight(32)
        if text:
            self._fix_button_width(button, (text,))
        return button

    def _card(self, zh, en, zh_hint, en_hint):
        card = Card(padding=(0, 0, 0, 0))
        layout = card.layout()
        layout.setSpacing(8)
        title = _label(size=17, weight=600)
        self._bind(title, zh, en)
        layout.addWidget(title)
        hint = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2, wrap=True)
        self._bind(hint, zh_hint, en_hint)
        layout.addWidget(hint)
        return card, layout

    def _setting_row(self, layout, zh, en, zh_hint, en_hint, control):
        row = QHBoxLayout()
        row.setSpacing(16)
        copy = QVBoxLayout()
        copy.setSpacing(3)
        title = _label(size=15, weight=600, wrap=True)
        self._bind(title, zh, en)
        copy.addWidget(title)
        hint = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2, wrap=True)
        self._bind(hint, zh_hint, en_hint)
        copy.addWidget(hint)
        row.addLayout(copy, 1)
        field = self._stepper(control) if isinstance(control, (QSpinBox, QDoubleSpinBox)) else control
        row.addWidget(field, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)
        return hint

    def _divider(self, layout):
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{T.C_BORDER}; border:none;")
        layout.addWidget(line)

    def _style_input(self, widget):
        widget.setLineEdit(_CaretEditor(widget))
        widget.setFixedWidth(76)
        widget.setFixedHeight(34)
        widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        widget.setKeyboardTracking(False)
        # Numeric fields deliberately use caret-only editing in this UI.
        # This also clears native spinbox selection on focus, drag and Ctrl+A.
        editor = widget.lineEdit()
        editor.selectionChanged.connect(editor.deselect)
        widget.setCorrectionMode(QAbstractSpinBox.CorrectionMode.CorrectToNearestValue)
        widget.setStyleSheet(
            f"QSpinBox,QDoubleSpinBox{{background:transparent; color:{T.C_TEXT};"
            f"border:none; border-radius:{T.R_SM}px; padding:3px 0; font-size:13px; font-weight:500;}}"
            f"QSpinBox,QDoubleSpinBox{{selection-background-color:{T.BRAND_SOFT};selection-color:{T.C_TEXT};}}"
        )

    def _stepper(self, control):
        """Keep the editable spinbox API inside a compact native-button stepper."""
        shell = QFrame()
        shell.setObjectName("SettingStepper")
        shell.setFixedSize(134, 36)
        shell.setStyleSheet(
            f"QFrame#SettingStepper{{background:{T.C_SURFACE}; border:1px solid transparent;"
            f"border-radius:{T.R_SM}px;}}"
        )
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        decrement = QPushButton("−")
        increment = QPushButton("+")
        for button in (decrement, increment):
            button.setFixedSize(28, 34)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.setAutoRepeat(True)
            button.setAutoRepeatDelay(400)
            button.setAutoRepeatInterval(100)
            button.setStyleSheet(
                f"QPushButton{{background:transparent; color:{T.C_TEXT2}; border:none;"
                f"border-radius:{T.R_SM - 2}px; padding:0; font-size:17px; font-weight:500;}}"
                f"QPushButton:hover{{background:{T.S_HOVER};color:{T.BRAND_MID};}}"
                f"QPushButton:focus{{border:1px solid {T.CONTROL_FOCUS};}}"
                f"QPushButton:pressed{{background:{T.C_BORDER};}}"
                f"QPushButton:disabled{{color:{T.CONTROL_BORDER};}}"
            )
        decrement.clicked.connect(control.stepDown)
        increment.clicked.connect(control.stepUp)
        layout.addWidget(decrement)
        layout.addWidget(control)
        layout.addWidget(increment)

        def refresh_limits(*_):
            decrement.setEnabled(control.value() > control.minimum())
            increment.setEnabled(control.value() < control.maximum())

        control.valueChanged.connect(refresh_limits)
        refresh_limits()
        self._steppers.append((control, decrement, increment))
        return shell

    def _int_input(self, value, minimum, maximum):
        widget = _IntegerInput()
        widget.setRange(min(minimum, int(value)), max(maximum, int(value)))
        widget.setValue(int(value))
        self._style_input(widget)
        return widget

    def _on_wait(self, value):
        config.NO_BLINK_ALERT_SEC = int(value)
        save_config()
        self._refresh_preview()

    def _on_interval(self, value):
        config.ALERT_INTERVAL_SEC = int(value)
        save_config()
        self._refresh_preview()

    def _on_sensitivity(self, value):
        config.BLINK_RATIO_THRESHOLD = float(value)
        save_config()

    def _on_frames(self, value):
        config.PROCESS_EVERY_N_FRAMES = int(value)
        self._refresh_frame_unit()
        save_config()

    def _select_closure(self, index, save=True):
        for i, button in enumerate(self._closure_modes):
            button.setChecked(i == index)
        self._closure_fields.setCurrentIndex(index)
        if save:
            self._on_min_closed()

    def _on_min_closed(self, *_):
        frames = self._closure_fields.currentIndex() == 1
        config.MIN_CLOSED_MS = 0 if frames else self._min_closed.value()
        config.MIN_CLOSED_FRAMES = self._closed_frames.value() if frames else 0
        self._refresh_detection_copy()
        save_config()

    def setSampleRate(self, hz_or_none):
        """Use recent detector samples only as context for manual timing."""
        interval = None
        if hz_or_none is not None and math.isfinite(hz_or_none) and hz_or_none > 0:
            ms = 1000 / hz_or_none
            if math.isfinite(ms):
                interval = max(1, round(ms))
        if interval != self._sample_interval_ms:
            self._sample_interval_ms = interval
            if self._min_closed.value() and not self._closure_fields.currentIndex():
                self._refresh_detection_copy()

    def _refresh_detection_copy(self):
        n = self._closed_frames.value()
        self._closed_frames.setSuffix(_tr(" 帧", " frame" if n == 1 else " frames"))
        if self._closure_fields.currentIndex() == 1:
            noun = "sample" if n == 1 else "samples"
            hint = _tr(f"连续 {n} 个有效采样都闭眼，睁开后计一次。",
                       f"Count on reopening after {n} consecutive closed-eye {noun}.")
            self._closed_frames.setAccessibleDescription(hint)
        elif not self._min_closed.value():
            hint = _tr("自动判断快速眨眼。增加时长可过滤短暂闭眼。", "Auto adapts to quick blinks. Set a time to filter shorter closures.")
        elif self._sample_interval_ms is None:
            hint = _tr("按实际闭眼时长判断。设为 0 恢复自动。",
                       "Uses measured closure time. Set to 0 for Auto.")
        else:
            interval = self._sample_interval_ms
            hint = _tr(f"近期采样间隔约 {interval} 毫秒。设为 0 恢复自动。",
                       f"Recent samples are about {interval} ms apart. Set to 0 for Auto.")
        self._min_closed_hint.setText(hint)
        self._min_closed.setAccessibleDescription(hint)

    def _refresh_frame_unit(self):
        self._frames.setSuffix(_tr(" 帧", " frame" if self._frames.value() == 1 else " frames"))

    def _on_sound(self, enabled):
        config.SOUND_ENABLED = bool(enabled)
        save_config()
        self._refresh_preview()
        self.soundToggled.emit(bool(enabled))

    def setSoundEnabled(self, enabled):
        """Synchronize external sound changes without emitting or saving again."""
        previous = self._sound.blockSignals(True)
        self._sound.setChecked(bool(enabled))
        self._sound.blockSignals(previous)
        self._refresh_preview()

    def _set_res(self, resolution):
        width, height = resolution.split("×")
        config.CAMERA_WIDTH, config.CAMERA_HEIGHT = int(width), int(height)
        self._res = resolution
        save_config()
        self._refresh_choices()

    def _open_project_link(self, action):
        self._link_error.setText("" if action() else _tr(
            "无法打开浏览器，请重试。", "Could not open your browser. Try again."))

    def _set_language(self, language):
        if language == getattr(config, "LANGUAGE", "en"):
            self._refresh_choices()
            return
        config.LANGUAGE = language
        save_config()
        self.retranslate()
        self.languageChanged.emit()

    def _choose_appearance(self, mode):
        if mode != config.THEME_MODE:
            self.themeChanged.emit(mode)
        self._refresh_choices()


    def _refresh_choices(self):
        for mode, button in self._appearance_buttons.items():
            button.setChecked(mode == config.THEME_MODE)
        for theme, button in self._theme_buttons.items():
            chosen = theme == config.SOUND_THEME
            button.setChecked(chosen)
            button.setAccessibleDescription(_tr("当前提示音" if chosen else "选择此提示音", "Selected sound" if chosen else "Choose this sound"))
        for resolution, button in self._res_buttons.items():
            button.setChecked(resolution == self._res)
        for language, button in self._lang_buttons.items():
            button.setChecked(language == getattr(config, "LANGUAGE", "en"))

    def _toggle_advanced(self, expanded):
        if expanded:
            self._show_tab(2)
        elif self._tab_stack.currentIndex() == 2:
            self._show_tab(0)

    def _update_advanced_label(self):
        self._advanced_button.setText(_tr("高级检测", "Advanced detection"))
        self._advanced_button.setAccessibleDescription(_tr("切换到高级检测设置", "Show advanced detection settings"))

    def _select_sound(self, theme):
        self._stop_preview()
        config.SOUND_THEME = theme
        save_config()
        self._refresh_choices()
        self._start_preview(sequence=False)

    def _preview_failed(self, message):
        self._preview_error = True
        self._track.setPlaying(None)
        self._preview_button.setChecked(False)
        self._audio_note.setText(_tr("试听失败，请检查声音输出", "Preview failed. Check audio output"))
        self._audio_note.setAccessibleDescription(message)

    def _toggle_preview(self):
        if self._preview_token is not None and self._preview_sequence:
            self._stop_preview()
            return
        self._start_preview(sequence=True)

    def _start_preview(self, sequence):
        from alert import AUDIO, sound_file
        self._stop_preview()
        self._preview_error = False
        self._preview_stage = 0
        self._preview_sequence = sequence
        self._audio_note.setAccessibleDescription("")
        try:
            self._preview_token = AUDIO.play(
                [sound_file(i) for i in (range(3) if sequence else (0,))], self, priority=2,
                on_stage=self.previewStage.emit, on_finished=self.previewFinished.emit,
                on_error=self.soundPreviewFailed.emit)
            self._refresh_audio_copy()
            if self._preview_token is None:
                self._audio_note.setText(_tr("微休息提示结束后可试听", "Preview after the break cue ends"))
        except Exception as error:
            self._preview_sequence = False
            self._preview_failed(str(error))

    def _preview_progress(self, token, stage):
        if token == self._preview_token and self._preview_sequence:
            self._preview_stage = stage
            self._track.setPlaying(stage)
            self._audio_note.setText(_tr(
                ("首次提示", "第二次提示", "第三次提示")[stage],
                ("First reminder", "Second reminder", "Third reminder")[stage]))

    def _preview_finished(self, token):
        if token == self._preview_token:
            self._preview_token = None
            self._preview_sequence = False
            self._refresh_audio_copy()

    def _stop_preview(self):
        from alert import AUDIO
        self._preview_token = None
        self._preview_sequence = False
        AUDIO.stop(self)
        self._refresh_audio_copy()

    def _refresh_audio_copy(self):
        self._preview_button.setChecked(bool(self._preview_token and self._preview_sequence))
        if not self._preview_button.isChecked():
            self._track.setPlaying(None)
        self._preview_button.setText(_tr("停止试听", "Stop preview") if self._preview_token and self._preview_sequence else _tr("试听三档", "Play all 3"))
        if self._preview_error:
            return
        if self._preview_token and self._preview_sequence:
            self._preview_progress(self._preview_token, self._preview_stage)
        else:
            self._audio_note.setText(_tr("三档依次试听 · 档位间停顿 0.8 秒", "Three stages · 0.8 s between cues"))

    def hideEvent(self, event):
        self._stop_preview()
        super().hideEvent(event)

    def _refresh_preview(self):
        first = int(config.NO_BLINK_ALERT_SEC)
        interval = int(config.ALERT_INTERVAL_SEC)
        self._summary.setText(_tr(
            f"持续睁眼 {first} 秒后提醒，每隔 {interval} 秒升级，第三档后保持。",
            f"Start after {first}s and advance every {interval}s, then repeat stage 3.",
        ))
        stages = (
            ("轻声提醒", "Gentle"),
            ("再次提醒", "A little clearer"),
            ("加强提醒", "More noticeable"),
        )
        for level, (name, timing) in enumerate(zip(self._stage_names, self._stage_times)):
            name.setText(_tr(*stages[level]))
            seconds = first + level * interval
            timing.setText(f"{seconds}{'+' if level == 2 else ''}" + _tr(" 秒", " s"))
        self._summary_sound.setText(
            _tr("声音与屏幕提示均已开启", "Sound and screen reminders are on")
            if self._sound.isChecked()
            else _tr("声音已关闭 · 屏幕提示保留", "Sound is off · screen reminders remain on")
        )

    def retranslate(self):
        """Refresh all local copy without rebuilding controls or changing values."""
        self.updates.retranslate()
        for widget, zh, en in self._copy:
            widget.setText(_tr(zh, en))
        self.preferences.retranslate()
        self._wait.setSuffix(_tr(" 秒", " s"))
        self._interval.setSuffix(_tr(" 秒", " s"))
        self._min_closed.setSuffix(_tr(" 毫秒", " ms"))
        self._min_closed.setSpecialValueText(_tr("自动", "Auto"))
        self._refresh_detection_copy()
        self._refresh_frame_unit()
        for control, zh, en in (
            (self._wait, "首次提醒等待秒数", "Seconds before the first reminder"),
            (self._interval, "后续提醒间隔秒数", "Seconds between reminder levels"),
            (self._sound, "声音提醒", "Reminder sounds"),
            (self._sensitivity, "闭眼比例阈值", "Eye-closure ratio threshold"),
            (self._min_closed, "最短闭眼时长（毫秒）", "Minimum closure time in milliseconds"),
            (self._closed_frames, "连续闭眼采样帧数", "Consecutive closed-eye samples"),
            (self._frames, "检测帧间隔", "Detection frame interval"),
        ):
            control.setAccessibleName(_tr(zh, en))
        for control, decrement, increment in self._steppers:
            field_name = control.accessibleName()
            decrement.setAccessibleName(_tr("减少", "Decrease ") + field_name)
            increment.setAccessibleName(_tr("增加", "Increase ") + field_name)
            decrement.setAccessibleDescription(decrement.accessibleName())
            increment.setAccessibleDescription(increment.accessibleName())
        self._refresh_audio_copy()
        if self._preview_error:
            self._audio_note.setText(_tr(
                "声音试听不可用，请检查应用内的声音文件。",
                "Sound preview is unavailable. Check the bundled sound files.",
            ))
        self._refresh_choices()
        self._update_advanced_label()
        self._refresh_preview()
