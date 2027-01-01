"""Startup and privacy controls. OS login state is read back, never inferred from preferences."""
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

import config
import history_store
import startup
import theme as T
from screens.settings import _Switch, _label, _segments, _tr
from widgets.soft_icon import SoftIcon


def _question(parent, title, detail, action, *, destructive=False):
    box = QDialog(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
    box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.setFixedWidth(398)
    box.setWindowTitle(title)
    outer = QVBoxLayout(box)
    outer.setContentsMargins(0, 0, 0, 0)
    panel = QFrame()
    panel.setObjectName("PreferenceQuestion")
    panel.setStyleSheet(f"QFrame#PreferenceQuestion{{background:{T.C_CARD};"
                        f"border:1px solid {T.C_BORDER};border-radius:{T.R_CARD}px;}}")
    outer.addWidget(panel)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(23, 22, 23, 20)
    layout.setSpacing(14)
    top = QHBoxLayout()
    top.addWidget(SoftIcon("shield" if destructive else "brand_eye", size=28, glyph_size=19))
    top.addWidget(_label(title, 17, weight=600), 1)
    layout.addLayout(top)
    note = _label(detail, 14, T.C_TEXT2, wrap=True)
    note.setMaximumHeight(180)
    note.setMinimumHeight(note.heightForWidth(350) + 2)
    layout.addWidget(note)
    buttons = QHBoxLayout()
    buttons.setSpacing(8)
    cancel = QPushButton(_tr("取消", "Cancel") if destructive else _tr("暂不开启", "Not now"))
    accept = QPushButton(action)
    for button in (cancel, accept):
        button.setAutoDefault(False)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(36)
        button.setStyleSheet(T.segment_style() + (
            f"QPushButton{{background:{T.C_SURFACE};color:{T.C_TEXT};}}"
            f"QPushButton:hover{{background:{T.S_HOVER};}}" if button is cancel else
            f"QPushButton{{background:{T.C_SURFACE};color:{T.BRAND};font-weight:600;}}"
            f"QPushButton:hover{{background:{T.BRAND_SOFT};}}"))
        buttons.addWidget(button, 1)
    cancel.clicked.connect(box.reject)
    accept.clicked.connect(box.accept)
    cancel.setDefault(True)
    cancel.setFocus()
    layout.addLayout(buttons)
    return box


class PreferencesPage(QWidget):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen
        self.switches = {}
        self.names = {}
        self._job = None
        self._cleanup_failed = False
        self._poll = QTimer(self)
        self._poll.setInterval(60)
        self._poll.timeout.connect(self._finish_job)
        grid = QHBoxLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(24)
        left, right = QVBoxLayout(), QVBoxLayout()
        for column in (left, right):
            column.setSpacing(16)
        grid.addLayout(left, 1)
        line = QFrame()
        line.setStyleSheet(f"background:{T.C_BORDER};border:none;")
        line.setFixedWidth(1)
        grid.addWidget(line)
        grid.addLayout(right, 1)

        self._text(left, "启动与后台", "Startup & background", title=True)
        self._switch(left, "login", "登录 Windows 时启动", "Launch at sign-in")
        self._switch(left, "START_MINIMIZED", "登录后只显示托盘图标", "Start in the tray at sign-in")
        self._switch(left, "CLOSE_TO_TRAY", "关闭窗口后留在托盘", "Keep running on close")
        screen._divider(left)
        self._switch(left, "PAUSE_ON_LOCK", "锁屏时关闭摄像头", "Turn camera off on lock")
        self._switch(left, "RESUME_ON_UNLOCK", "解锁或唤醒后恢复监测", "Resume after unlock or wake")
        self.camera = self._group(left, ("启动时的摄像头", "Camera at launch"),
                                  (("记住上次", "Remember"), ("关闭", "Off"), ("开启", "On")),
                                  self._camera)
        self._text(left, "启动偏好在下次打开 Dryless 时生效。", "Applies the next time you open Dryless.", note=True)
        left.addStretch(1)
        self._text(right, "隐私与数据", "Privacy & data", title=True)
        self._switch(right, "OFFLINE_MODE", "离线模式", "Offline mode")
        self._text(right, "停用 GitHub 更新检查和外部链接。", "Blocks update checks and external links.", note=True)
        screen._divider(right)
        self._switch(right, "SAVE_HISTORY", "保存眨眼记录", "Save blink history")
        self._text(right, "关闭后仍实时监测，旧记录按期限保留。", "Live detection continues. Retention still applies.", note=True)
        self.days = self._group(right, ("保留时长", "Keep history for"),
                                (("永久", "Forever"), ("90 天", "90 days"), ("30 天", "30 days")),
                                self._retention)
        self.clear = screen._button()
        screen._bind(self.clear, "清空本机历史…", "Clear local history…", fixed_width=False)
        self.clear.setStyleSheet(T.segment_style() +
                                 f"QPushButton{{background:{T.C_SURFACE};}}"
                                 f"QPushButton:hover{{background:{T.S_HOVER};}}")
        self.clear.clicked.connect(self._clear)
        right.addWidget(self.clear)
        self.notice = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2, wrap=True)
        self.notice.setFixedHeight(40)
        right.addWidget(self.notice)
        right.addStretch(1)
        self.sync()

    def _text(self, layout, zh, en, title=False, note=False):
        text = _label(size=17 if title else T.TYPE_CAPTION if note else 14,
                      color=T.C_TEXT2 if note else T.C_TEXT, weight=600 if title else 400, wrap=True)
        self.screen._bind(text, zh, en)
        layout.addWidget(text, 1 if isinstance(layout, QHBoxLayout) else 0)

    def _switch(self, column, key, zh, en):
        row = QHBoxLayout()
        self._text(row, zh, en)
        switch = _Switch()
        switch.clicked.connect(lambda value: self._toggle(key, value))
        self.names[key] = (zh, en)
        self.switches[key] = switch
        row.addWidget(switch)
        column.addLayout(row)

    def _group(self, column, name, values, handler):
        group = QVBoxLayout()
        group.setSpacing(6)
        self._text(group, *name)
        frame, row = _segments()
        buttons = []
        for index, pair in enumerate(values):
            button = self.screen._button(checkable=True)
            self.screen._bind(button, *pair, fixed_width=False)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda checked, i=index: handler(i))
            row.addWidget(button, 1)
            buttons.append(button)
        group.addWidget(frame)
        column.addLayout(group)
        return buttons

    def retranslate(self):
        for key, pair in self.names.items():
            self.switches[key].setAccessibleName(_tr(*pair))
        self.notice.setText(self._failure_text() if self._cleanup_failed else "")

    @staticmethod
    def _failure_text():
        return _tr("未能完整清理历史，请检查本机存储和文件权限。",
                   "History cleanup incomplete. Check storage and file permissions.")

    def sync(self):
        switches = self.switches
        for key, switch in switches.items():
            switch.setChecked(startup.is_enabled() if key == "login" else getattr(config, key))
        switches["login"].setEnabled(startup.is_supported())
        switches["START_MINIMIZED"].setEnabled(switches["login"].isChecked())
        switches["SAVE_HISTORY"].setEnabled(self._job is None)
        self.clear.setEnabled(self._job is None)
        current = 0 if config.REMEMBER_CAMERA else 1 + int(config.CAMERA_ENABLED_ON_START)
        for i, button in enumerate(self.camera):
            button.setChecked(i == current)
        for days, button in zip((0, 90, 30), self.days):
            button.setChecked(days == config.HISTORY_RETENTION_DAYS)
            button.setEnabled(self._job is None)

    def _save(self, **changes):
        before = {key: getattr(config, key) for key in changes}
        for key, value in changes.items():
            setattr(config, key, value)
        if config.save_config():
            if not self._cleanup_failed:
                self.notice.clear()
            return True
        for key, value in before.items():
            setattr(config, key, value)
        self.notice.setText(_tr("无法保存设置，请检查本机存储。", "Settings could not be saved. Check local storage."))
        self.sync()
        return False

    def _toggle(self, key, value):
        if key == "login":
            if startup.set_enabled(value):
                self._save(AUTOSTART_ASKED=True)
            else:
                self.notice.setText(_tr("无法更改 Windows 启动项。", "Could not change the Windows startup item."))
        elif self._save(**{key: value}):
            if key == "OFFLINE_MODE":
                self.screen.offlineChanged.emit(value)
            elif key == "SAVE_HISTORY":
                self._start_job()
        self.sync()

    def _camera(self, index):
        # Changing a future launch policy must not change the current capture.
        if not self.camera[index].isChecked():
            self.sync()
            return
        active = bool(getattr(self.window(), "_accept_camera", False))
        if self._save(REMEMBER_CAMERA=index == 0, CAMERA_ENABLED_ON_START=active if index == 0 else index == 2):
            self.screen.cameraPolicySaved.emit()
        self.sync()

    def _retention(self, index):
        days = (0, 90, 30)[index]
        old = config.HISTORY_RETENTION_DAYS
        self.sync()
        if days == old:
            return
        if days and (not old or days < old):
            self._confirm(days)
        else:
            self._apply_days(days)

    def _clear(self):
        self._confirm(None)

    def _confirm(self, days):
        clearing = days is None
        box = _question(self.window(),
                        _tr("清空本机历史？", "Clear local history?") if clearing else
                        _tr(f"只保留最近 {days} 天？", f"Keep the last {days} days?"),
                        _tr("这会永久删除当前资料中的" + ("全部记录" if clearing else "过期记录") +
                            "和旧备份。已导出的 CSV 和其他版本的资料不受影响。",
                            ("All records" if clearing else "Older records") +
                            " and legacy backups in this profile will be permanently deleted. "
                            "Exported CSVs and other profiles are unaffected."),
                        _tr("清空历史", "Clear history") if clearing else _tr("确认更改", "Apply"),
                        destructive=True)
        box.accepted.connect(lambda: self._start_job(clear=True) if clearing else self._apply_days(days))
        box.open()

    def _apply_days(self, days):
        if self._save(HISTORY_RETENTION_DAYS=days):
            self._start_job()

    def maintain_history(self, refresh=False):
        if config.HISTORY_RETENTION_DAYS and self._job is None:
            self._start_job(automatic=True, refresh=refresh)

    def _start_job(self, *, clear=False, automatic=False, refresh=True):
        self._automatic = automatic
        self._refresh = refresh
        self._clearing = clear
        try:
            self._job = (history_store.clear_history_async() if clear else history_store.apply_policy_async())
        except RuntimeError:
            self._cleanup_failed = True
            self.screen.maintenanceFailed.emit(True)
            self.notice.setText(self._failure_text())
            return
        if clear:
            self.screen.historyCleared.emit(history_store.history_cutoff())
        self._poll.start()
        self.sync()

    def _finish_job(self):
        if not self._job.done():
            return
        self._poll.stop()
        try:
            count = self._job.result()
            if self._clearing:
                self.notice.setText(_tr("本机历史已清空。", "Local history cleared."))
            elif count and not self._automatic:
                self.notice.setText(_tr(f"已删除 {count} 条记录。", f"Records removed: {count}"))
            else:
                self.notice.clear()
            self._cleanup_failed = False
        except Exception:
            self._cleanup_failed = True
            self.notice.setText(self._failure_text())
        self._job = None
        self.sync()
        self.screen.maintenanceFailed.emit(self._cleanup_failed)
        if self._refresh:
            self.screen.historyChanged.emit()

    def offer_login(self, window):
        if config.AUTOSTART_ASKED or not startup.is_supported() or startup.is_enabled():
            return
        if not self._save(AUTOSTART_ASKED=True):
            return
        camera = (_tr("登录时会自动开启摄像头。", "Your camera will turn on at sign-in.")
                  if config.CAMERA_ENABLED_ON_START else
                  _tr("登录时摄像头保持关闭。", "Your camera will stay off at sign-in."))
        detail = camera + _tr("可在“启动与隐私”中更改启动方式。", " Change this in Startup & privacy.")
        box = _question(window, _tr("登录时启动 Dryless？", "Launch Dryless at sign-in?"),
                        detail, _tr("开启自启", "Enable"))
        def enable_login():
            self._toggle("login", True)
            if not self.switches["login"].isChecked():
                window._on_nav("settings")
                self.screen._show_tab(3)
        box.accepted.connect(enable_login)
        box.show()
