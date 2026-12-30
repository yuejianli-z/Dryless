"""Compact workspace navigation with neutral icons and shared type."""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QSizePolicy,
)
from PyQt6.QtCore import Qt, pyqtSignal, QRectF, QSize
from PyQt6.QtGui import QPainter, QColor, QPen, QIcon, QPixmap, QFont
import theme as T
from .toggle import Toggle
from .matte_surface import MatteSurface
from .soft_icon import icon, SoftIcon
from .status_light import StatusLight, state_color
from .star_prompt import StarPrompt
from i18n import t
from project_links import open_project


def _icon(name: str, active: bool) -> QPixmap:
    """生成 18×18 线性图标（monitor/stats/settings）。"""
    pix = QPixmap(18, 18)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(T.C_TEXT) if active else QColor(T.S_TEXT_DIM)
    pen = QPen(c)
    pen.setWidthF(1.4)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "monitor":
        p.drawEllipse(QRectF(1, 4, 16, 10))
        p.setBrush(c)
        p.drawEllipse(QRectF(6.5, 6.5, 5, 5))
    elif name == "stats":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(2, 10, 3, 5), 1, 1)
        p.drawRoundedRect(QRectF(7.5, 7, 3, 8), 1, 1)
        p.drawRoundedRect(QRectF(13, 4, 3, 11), 1, 1)
    elif name == "settings":
        p.drawEllipse(QRectF(6, 6, 6, 6))
        for (x1, y1, x2, y2) in [
            (9, 1.5, 9, 3.5), (9, 14.5, 9, 16.5),
            (1.5, 9, 3.5, 9), (14.5, 9, 16.5, 9),
        ]:
            p.drawLine(int(x1), int(y1), int(x2), int(y2))
    p.end()
    return pix


class _NavButton(QPushButton):
    def __init__(self, name, label, parent=None):
        super().__init__(parent)
        self.setFont(T.ui_font(T.TYPE_NAV, 500))
        self._has_update = False
        self._name = name
        self._active = False
        self._label = label
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44)
        self.setIconSize(QSize(28, 28))
        self._refresh()

    def setUpdateAvailable(self, available):
        self._has_update = bool(available)
        self._refresh()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._has_update:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(T.BRAND))
            painter.drawEllipse(QRectF(self.width() - 22, self.height()/2 - 3.5, 7, 7))

    def setActive(self, active: bool):
        self._active = active
        self.setChecked(active)
        self._refresh()

    def _refresh(self):
        self.setIcon(icon({'monitor':'eye','stats':'chart','settings':'settings'}[self._name],28,tile=True))
        self.setText(f"  {self._label}")
        if self._has_update:
            from config import LANGUAGE
            self.setAccessibleName(self._label + ("，有新版本" if LANGUAGE == "zh" else ", update available"))
        else:
            self.setAccessibleName(self._label)
        bg = T.NAV_CURRENT if self._active else "transparent"
        text = T.BRAND if self._active else T.S_TEXT_DIM
        weight = 600 if self._active else 500
        self.setStyleSheet(
            f"QPushButton{{"
            f"  background:{bg};"
            f"  border:none; border-radius:10px;"
            f"  text-align:left; padding-left:10px;"
            f"  color:{text}; font-size:{T.TYPE_NAV}px; font-weight:{weight};"
            f"}}"
            f"QPushButton:hover{{background:{T.NAV_CURRENT if self._active else T.S_HOVER};}}"
            f"QPushButton:pressed{{background:{T.S_ACTIVE};}}"
        )


class Sidebar(QWidget):
    navChanged = pyqtSignal(str)
    closeClicked = pyqtSignal()
    minClicked = pyqtSignal()
    maxClicked = pyqtSignal()
    soundToggled = pyqtSignal(bool)

    NAV = [("monitor", "nav_monitor"), ("stats", "nav_stats"), ("settings", "nav_settings")]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(198)
        self.setObjectName("Sidebar")
        self.setStyleSheet(
            f"QWidget#Sidebar{{background:{T.S_BG};border:none;}}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Logo / identity
        idt = QWidget(self)
        idt.setObjectName("SidebarIdent")
        idt.setStyleSheet(
            f"QWidget#SidebarIdent{{background:transparent;"
            f"border-bottom:none;}}"
        )
        idt_lay = QVBoxLayout(idt)
        idt.setFixedHeight(108)
        idt_lay.setContentsMargins(20, 9, 14, 25)
        idt_lay.setSpacing(3)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        logo = SoftIcon("brand_eye", size=28, glyph_size=23)
        row.addWidget(logo)
        self._title_lbl = QLabel(t("app_name"))
        f = QFont("Georgia")
        f.setPixelSize(29)
        f.setItalic(True)
        f.setWeight(QFont.Weight.DemiBold)
        f.setKerning(True)
        f.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0)
        self._title_lbl.setFont(f)
        self._title_lbl.setStyleSheet(f"color:{T.S_TEXT}; background:transparent; border:none;")
        row.addWidget(self._title_lbl)
        row.addStretch(1)
        idt_lay.addLayout(row)

        self._subtitle_lbl = QLabel(t("subtitle"))
        self._subtitle_lbl.setObjectName("SidebarSubtitle")
        self._subtitle_lbl.setWordWrap(True)
        self._subtitle_lbl.setStyleSheet(f"color:{T.S_TEXT_DIM}; font-size:12px; padding-left:0px; background:transparent; border:none;")
        self._subtitle_lbl.setFont(T.ui_font(12))
        self._subtitle_lbl.setFixedHeight(20)
        idt_lay.addWidget(self._subtitle_lbl)
        root.addWidget(idt)

        # Nav area
        nav = QWidget(self)
        nav.setObjectName("SidebarNav")
        nav.setStyleSheet(f"QWidget#SidebarNav{{background:transparent;}}")
        nav_lay = QVBoxLayout(nav)
        nav_lay.setContentsMargins(12, 0, 12, 12)
        nav_lay.setSpacing(5)

        self._menu_lbl = QLabel(t("main_menu"))
        self._menu_lbl.setStyleSheet(
            f"color:{T.S_TEXT_DIM}; font-size:12px; letter-spacing:1px; background:transparent; border:none;"
            f"padding:0 10px 8px 10px; font-weight:500;"
        )
        self._menu_lbl.hide()

        self._buttons = {}
        for name, label_key in self.NAV:
            btn = _NavButton(name, t(label_key))
            btn.clicked.connect(lambda _c=False, n=name: self._select(n))
            nav_lay.addWidget(btn)
            self._buttons[name] = btn

        nav_lay.addStretch(1)
        root.addWidget(nav, 1)

        # Permanent blank slot keeps navigation and footer fixed when alerts change.
        self.alert_host = QWidget(self)
        self.alert_host.setFixedHeight(156)
        self.alert_host.setStyleSheet("background:transparent;border:none;")
        alert_layout = QVBoxLayout(self.alert_host)
        alert_layout.setContentsMargins(12, 0, 12, 12)
        alert_layout.setSpacing(0)
        root.addWidget(self.alert_host)

        # Bottom status
        bot = QWidget(self)
        bot.setObjectName("SidebarBot")
        bot.setStyleSheet(
            f"QWidget#SidebarBot{{background:transparent;"
            f"border-top:none;}}"
        )
        bot_lay = QVBoxLayout(bot)
        bot_lay.setContentsMargins(14, 12, 14, 14)
        bot_lay.setSpacing(8)

        self._status_tile = QFrame()
        self._status_tile.setObjectName("SidebarStatusTile")
        # This is a read-only signal, not a second action. Keep the live state
        # visually centred while reserving the filled treatment for GitHub.
        self._status_tile.setFixedHeight(28)
        self._status_tile.setStyleSheet(
            "QFrame#SidebarStatusTile{background:transparent;border:none;}")
        face_row = QHBoxLayout(self._status_tile)
        face_row.setContentsMargins(0, 0, 0, 0)
        face_row.setSpacing(6)
        face_row.addStretch(1)
        self._face_dot = StatusLight(size=16)
        face_row.addWidget(self._face_dot)
        self._face_label = QLabel(t("status_waiting"))
        self._face_label.setFont(T.ui_font(12))
        self._face_label.setFixedHeight(18)
        self._face_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._face_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._face_label.setStyleSheet(f"color:{T.S_TEXT_DIM};font-size:12px;background:transparent;border:none;")
        face_row.addWidget(self._face_label)
        face_row.addStretch(1)
        bot_lay.addWidget(self._status_tile)

        self._project_button = QPushButton("Star on GitHub")
        self._star_prompt = None
        self._project_button.setFont(T.ui_font(13, 600))
        self._project_button.setFixedHeight(36)
        self._project_button.setIcon(icon("github", 18))
        self._project_button.setIconSize(QSize(18, 18))
        self._project_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._project_button.setAccessibleName("Star on GitHub")
        self._project_button.setAccessibleDescription("Open the Dryless project in your browser")
        self._project_button.setStyleSheet(
            f"QPushButton{{color:{T.BRAND};background:{T.C_CARD};border:none;outline:none;"
            "border-radius:10px;padding:0 6px;text-align:center;}"
            f"QPushButton:hover,QPushButton:focus{{background:{T.BRAND_SOFT};color:{T.BRAND_HOVER};}}"
            f"QPushButton:pressed{{background:{T.S_ACTIVE};}}")
        self._project_button.clicked.connect(lambda: self._open_project())
        bot_lay.addWidget(self._project_button)


        sound_row = QHBoxLayout(); sound_row.setSpacing(0)
        self._sound_lbl = QLabel(t("sound_toggle"))
        self._sound_lbl.setStyleSheet(f"color:{T.S_TEXT_DIM}; font-size:12px; background:transparent; border:none;")
        sound_row.addWidget(self._sound_lbl)
        sound_row.addStretch(1)
        self._sound = Toggle(value=True, small=True)
        self._sound.toggled.connect(self.soundToggled)
        sound_row.addWidget(self._sound)
        self._sound_lbl.hide()
        self._sound.hide()

        root.addWidget(bot)

        self._material = MatteSurface(self)
        self.setActive("monitor")
        self.setStatus("waiting", t("status_waiting"))

    # ── API ───────────────────────────────────────────────
    def bindStarPrompt(self, stats, monitor):
        self._star_prompt = StarPrompt(self, stats, monitor)

    def _open_project(self):
        if self._star_prompt:
            self._star_prompt.dismiss()
        if open_project():
            self._project_button.setText("Star on GitHub")
        else:
            from config import LANGUAGE
            self._project_button.setText("重试打开 GitHub" if LANGUAGE == "zh" else "Retry GitHub")

    def setActive(self, name: str):
        if self._star_prompt and name != "stats":
            self._star_prompt.cancel()
        for k, b in self._buttons.items():
            b.setActive(k == name)

    def _select(self, name: str):
        self.setActive(name)
        self.navChanged.emit(name)

    def setStatus(self, key: str, label: str):
        if getattr(self, '_status_key', None) == key and self._face_label.text() == label:
            return
        self._status_key, self._status_label = key, label
        if self._star_prompt:
            self._star_prompt.statusChanged()
        self._face_dot.setState(key)
        self._face_label.setText(label)
        self._face_label.setAccessibleDescription(label)
        self._face_label.setStyleSheet(
            f"color:{state_color(key).name()};font-size:12px;background:transparent;border:none;")

    def setFace(self, detected: bool):
        """Compatibility for callers without the complete monitoring state."""
        self._face_detected = bool(detected)
        self.setStatus("detected" if detected else "no_face", t("face_locked" if detected else "face_none"))

    def soundValue(self):
        return self._sound.value()

    def setSoundValue(self, v):
        self._sound.setValue(v, emit=False)

    def retranslate(self):
        """Update all labels to current language."""
        self._title_lbl.setText(t("app_name"))
        self._subtitle_lbl.setText(t("subtitle"))
        self._menu_lbl.setText(t("main_menu"))
        if self._star_prompt:
            self._star_prompt.retranslate()
        for name, label_key in self.NAV:
            self._buttons[name]._label = t(label_key)
            self._buttons[name]._refresh()
        self._sound_lbl.setText(t("sound_toggle"))


def _eye_logo() -> QPixmap:
    pix = QPixmap(18, 18)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(T.BRAND))
    pen.setWidthF(1.2)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(1.5, 4.5, 15, 9))
    p.setBrush(QColor(T.BRAND))
    p.drawEllipse(QRectF(6.5, 6.5, 5, 5))
    p.setBrush(QColor("#FFFFFF"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QRectF(8, 8, 2, 2))
    p.end()
    return pix
