"""A quiet, non-modal update row. Only the primary action can open a browser."""
from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy

import config
import theme as T
from update_check import UpdateChecker


def _copy(zh, en):
    return zh if config.LANGUAGE == 'zh' else en


class UpdateRow(QWidget):
    availabilityChanged = pyqtSignal(bool)

    def __init__(self, toggle, parent=None):
        super().__init__(parent)
        self.checker = UpdateChecker(self)
        self.checker.finished.connect(self._receive)
        self.checker.clearAvailable.connect(self._clear_available)
        self.release = None
        self._state = 'idle'
        self._auto = toggle
        self._auto.setChecked(self.checker.enabled)
        self._auto.toggled.connect(self._change_policy)
        self._auto.setVisible(not self.checker.preview)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        copy = QVBoxLayout()
        copy.setSpacing(3)
        self.title = QLabel()
        self.title.setFont(T.ui_font(15, 600))
        self.title.setStyleSheet(f'color:{T.C_TEXT};background:transparent;')
        self.detail = QLabel()
        self.detail.setFont(T.ui_font(T.TYPE_CAPTION))
        self.detail.setStyleSheet(f'color:{T.C_TEXT2};background:transparent;')
        for label in (self.title, self.detail):
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setFixedHeight(23 if label == self.title else 20)
            copy.addWidget(label)
        row.addLayout(copy, 1)
        self.policy = QLabel()
        self.policy.setStyleSheet(f'color:{T.C_TEXT2};font-size:13px;background:transparent;')
        self.policy.setVisible(not self.checker.preview)
        row.addWidget(self.policy)
        row.addWidget(self._auto)
        self.skip = QPushButton()
        self.action = QPushButton()
        for button in (self.skip, self.action):
            button.setFixedHeight(36)
            button.setFixedWidth(166)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(T.segment_style())
            row.addWidget(button)
        self.action.setStyleSheet(
            f'QPushButton{{background:{T.C_SURFACE};border:1px solid transparent;'
            f'border-radius:10px;color:{T.BRAND};font-size:14px;font-weight:600;}}'
            f'QPushButton:hover{{background:{T.BRAND_SOFT};color:{T.BRAND_HOVER};}}'
            f'QPushButton:focus{{border-color:{T.CONTROL_FOCUS};}}'
            f'QPushButton:disabled{{color:{T.C_TEXT3};}}')
        self.skip.clicked.connect(self._skip)
        self.action.clicked.connect(self._activate)
        self.retranslate()

    def _change_policy(self, enabled):
        if not self.checker.set_enabled(enabled):
            self._auto.blockSignals(True)
            self._auto.setChecked(self.checker.enabled)
            self._auto.blockSignals(False)
            self._state = 'save_error'
        elif not enabled:
            self._state = 'idle'
        self.retranslate()

    def _activate(self):
        if config.OFFLINE_MODE:
            return
        if self.release:
            if not QDesktopServices.openUrl(QUrl(self.release.url)):
                self._state = 'browser_error'
        elif self.checker.check(manual=True):
            self._state = 'busy'
        self.retranslate()

    def _receive(self, result):
        if config.OFFLINE_MODE:
            return
        if result.status == 'available':
            self.release = result
            self._state = 'available'
            self.availabilityChanged.emit(True)
        elif result.manual:
            self._clear_available(result.status)
            return
        self.retranslate()

    def _clear_available(self, state='idle'):
        if self.release:
            self.release = None
            self.availabilityChanged.emit(False)
        self._state = state
        self.retranslate()

    def _skip(self):
        if self.release and self.checker.skip(self.release.version):
            self._clear_available('skipped')
        else:
            self._state = 'save_error'
            self.retranslate()

    def retranslate(self):
        self.policy.setText(_copy('自动检查', 'Check daily'))
        self._auto.setAccessibleName(_copy('每天自动检查更新', 'Automatically check for updates daily'))
        self.title.setText(_copy('软件更新', 'Software updates'))
        self.skip.setText(_copy('跳过此版本', 'Skip this version'))
        self.skip.setVisible(bool(self.release))
        self.action.setEnabled(not config.OFFLINE_MODE and self._state != 'busy')
        self._auto.setEnabled(not config.OFFLINE_MODE)
        previous = self._auto.blockSignals(True)
        self._auto.setChecked(not config.OFFLINE_MODE and self.checker.enabled)
        self._auto.blockSignals(previous)
        self.action.setText(_copy('查看新版', 'View release') if self.release else (
            _copy('正在检查…', 'Checking…') if self._state == 'busy' else _copy('检查更新', 'Check for updates')))
        idle = (_copy('试用版仅手动检查 GitHub 正式版。', 'Preview builds check GitHub only on request.')
                if self.checker.preview else
                _copy('仅查询 GitHub 上的正式版。', 'Checks stable releases on GitHub.'))
        status = {
            'busy': _copy('正在查询 GitHub…', 'Checking GitHub…'),
            'error': _copy('暂时无法连接 GitHub，请稍后重试。', 'Could not check GitHub. Try again later.'),
            'no_package': _copy('暂无适用于 Windows 的安装包。', 'No Windows installer is available yet.'),
            'current': _copy('暂无更新的正式版。', 'No newer stable release.'),
            'skipped': _copy('已跳过，可随时手动检查。', 'Skipped. You can still check manually.'),
            'browser_error': _copy('未能打开浏览器，请重试。', 'Could not open browser. Please retry.'),
            'save_error': _copy('无法保存偏好，请重试。', 'Could not save preference. Please retry.'),
        }
        if self.release:
            self.title.setText(_copy('发现新版本', 'New release') + '  v' + self.release.version)
            idle = _copy('将在浏览器打开 GitHub。', 'Opens GitHub in your browser.')
        self.detail.setText(_copy('离线模式已开启，更新检查已暂停。', 'Offline mode pauses update checks.')
                            if config.OFFLINE_MODE else status.get(self._state, idle))
