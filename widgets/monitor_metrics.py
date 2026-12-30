"""Compact live instruments; real values, common frequency colours, no hover popups."""
import math
from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget, QSizePolicy
import config
import theme as T
from microbreak import PRESENCE_SECONDS
from widgets.time_bubble_chart import _color


def _tr(zh, en):
    return zh if config.LANGUAGE == 'zh' else en


_EYE_LABELS = {
    'open': ('睁眼', 'Eyes open'),
    'closed': ('闭眼', 'Eyes closed'),
    'opening': ('正在睁眼', 'Eyes opening'),
    'resting': ('闭眼休息中', 'Resting with eyes closed'),
    'absent': ('未识别到人脸', 'No face detected'),
    'calibrating': ('正在校准', 'Calibrating'),
    'unknown': ('暂时看不清眼睛', 'Eyes not in clear view'),
}


class MonitorMetrics(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(185)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.state = {}
        self.ready = False
        self.running = False
        self.paused = False
        self.present = False
        self._display_key = None
        self._fonts = {}

    def setState(self, state, ready, running, paused, status=None):
        self.state = dict(state)
        self.ready, self.running, self.paused = ready, running, paused
        presence = state.get('presence')
        self.present = presence in ('face', 'person') if presence is not None else bool(state.get('face'))
        value = self.rate
        # A blink can change the description without changing any painted value.
        description = _tr('最近 60 秒 ', 'Last 60 seconds ') + (
            f'{value:.1f} /min' if value is not None else _tr('暂无数据', 'No data'))
        name = _tr('实时眨眼与微休息', 'Live blinks and microbreak')
        if running:
            total = state.get('total')
            if total is not None:
                count = _tr(f'本次眨眼 {total} 次', f'Blinks this session {total}')
                description += _tr('。', '. ') + count
                # Windows UI Automation exposes the name more reliably than the description.
                if presence is not None:
                    name += ' · ' + count
            if presence is not None and status:
                description += _tr('。', '. ') + status
            else:
                eyes = _EYE_LABELS.get(state.get('display_eye_state', state.get('eye_state')))
                if eyes:
                    description += _tr('。', '. ') + _tr(*eyes)
        if self.accessibleName() != name:
            self.setAccessibleName(name)
        if self.accessibleDescription() != description:
            self.setAccessibleDescription(description)

        # Detector metadata and minute history can change without changing a pixel.
        key = (
            ready, running, paused, value, self.present, state.get('no_blink'),
            state.get('reminder_elapsed'), state.get('alert_level'),
            state.get('microbreak_active'), state.get('microbreak_presence'),
            config.NO_BLINK_ALERT_SEC, config.ALERT_INTERVAL_SEC, config.LANGUAGE, T.APPEARANCE,
        )
        if key == self._display_key:
            return
        self._display_key = key
        if self.isVisible() and not self.window().isMinimized():
            self.update()

    @property
    def rate(self):
        value = self.state.get('rolling_rate')
        return value if self.running and self.ready and value is not None and math.isfinite(value) else None

    @property
    def blink_progress(self):
        if not self.running or not self.ready or self.paused or self.state.get('microbreak_active'):
            return 0.
        threshold = max(1., config.NO_BLINK_ALERT_SEC + 2*config.ALERT_INTERVAL_SEC)
        return min(1., max(0., self.state.get('reminder_elapsed', self.state.get('no_blink', 0.)))/threshold)

    @property
    def _presence_seconds(self):
        if not self.running or self.paused:
            return 0.
        return min(PRESENCE_SECONDS, max(0., self.state.get('microbreak_presence', 0.)))

    @property
    def break_progress(self):
        return self._presence_seconds / PRESENCE_SECONDS

    @property
    def break_remaining(self):
        # Converting a fractional bar back to seconds can add a second at exact ticks.
        return math.ceil(PRESENCE_SECONDS - self._presence_seconds)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        half = (width-24)/2
        body_height = height-58
        diameter = min(half-10, body_height-34, 192)
        center_y = (body_height+22)/2
        heading_y = max(0., center_y - diameter/2 - 31)
        self._main_rect = QRectF(0, 0, width, body_height)
        self._break_rect = QRectF(0, height-53, width, 53)

        def text(rect, value, size=13, color=T.C_TEXT2, weight=400, align=Qt.AlignmentFlag.AlignLeft):
            key = (size, weight)
            if key not in self._fonts:
                self._fonts[key] = T.ui_font(size, weight)
            p.setFont(self._fonts[key])
            p.setPen(QColor(color))
            p.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, value)

        # Use one rail color and identical rounded ends for all three meters.
        # A normal control fill almost disappears on warm grey at this weight.
        rail = QColor(T.C_BORDER if T.DARK else T.C_SURFACE)
        def track(rect, portion, color):
            radius = rect.height() / 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rail)
            p.drawRoundedRect(rect, radius, radius)
            if portion > 0:
                p.setBrush(QColor(color))
                length = max(2., rect.width()*portion)
                p.drawRoundedRect(QRectF(rect.x(), rect.y(), length, rect.height()),
                                  min(length/2, radius), radius)

        # Two fixed, equal columns keep language switches and live updates still.
        center = Qt.AlignmentFlag.AlignHCenter
        text(QRectF(0, heading_y, half, 22), _tr('持续睁眼', 'Eyes open'), 14, weight=500, align=center)
        text(QRectF(half+24, heading_y, half, 22), _tr('最近 60 秒', 'Last 60 seconds'), 14, weight=500, align=center)
        seconds = max(0., self.state.get('no_blink', 0.))
        level = int(self.state.get('alert_level', -1))
        micro = bool(self.state.get('microbreak_active')) and self.running and not self.paused
        active = self.running and self.ready
        accent = T.ALERT_LEVELS[min(2, level)]['c'] if active and not self.paused and not micro and level >= 0 else T.BRAND
        number = f'{seconds:.1f}' if active else '—'
        numeral = (34 if T.DARK else 32) if diameter >= 135 else 26
        # Both values, units and scales share baselines, even in the narrow mode.
        value_y = center_y-32
        unit_y = center_y+10
        unit_size = 13 if T.DARK and diameter >= 135 else 12
        text(QRectF(0, value_y, half, 42), number, numeral, T.C_TEXT, 500, center)
        text(QRectF(0, unit_y, half, 18), _tr('秒', 'seconds'), unit_size, align=center)
        bar_y = round(min(body_height-23, center_y + max(32., diameter*.30)))
        track(QRectF(0, bar_y, half, 5), self.blink_progress, accent)
        last = max(1., config.NO_BLINK_ALERT_SEC+2*config.ALERT_INTERVAL_SEC)
        ticks = [config.NO_BLINK_ALERT_SEC+i*config.ALERT_INTERVAL_SEC for i in range(3)]
        centers = [min(half-13, max(13, half*v/last)) for v in ticks]
        cramped = min(b-a for a,b in zip(centers, centers[1:])) < 32
        elapsed = self.state.get('reminder_elapsed', seconds)
        next_tick = next((i for i, v in enumerate(ticks) if elapsed < v), 2) if active else 0
        self._tick_labels = []
        for i in range(3):
            value = ticks[i]
            x = half*value/last
            # The rounded end itself marks the third threshold.
            if i < 2:
                p.setPen(QPen(QColor(T.C_CARD), 2))
                p.drawLine(QPointF(x, bar_y), QPointF(x, bar_y+5))
            if not cramped or i == next_tick:
                self._tick_labels.append(value)
                highlight = T.DARK and active and not self.paused and not micro and i == next_tick
                text(QRectF(centers[i]-15, bar_y+8, 30, 17), f'{value:g}s',
                     12 if T.DARK else 11, accent if highlight else T.C_TEXT2,
                     500 if highlight else 400, center)

        # Arc is a frequency scale, not a progress/health percentage.
        ring = QRectF(half+24+(half-diameter)/2, center_y-diameter/2, diameter, diameter)
        value = self.rate
        scale = 40
        self._ring_rect, self._ring_scale = ring, scale
        pen = QPen(rail, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(ring.adjusted(5, 5, -5, -5), 225*16, -270*16)
        if value is not None and value > 0:
            pen.setColor(_color(value, 16)); p.setPen(pen)
            p.drawArc(ring.adjusted(5, 5, -5, -5), 225*16, round(-270*16*min(1., value/scale)))
        text(QRectF(ring.x(), value_y, diameter, 42), f'{value:.1f}' if value is not None else '—', numeral, T.C_TEXT, 500, center)
        text(QRectF(ring.x(), unit_y, diameter, 18), _tr('次/分', 'blinks/min') if value is not None else (_tr('采集中', 'Collecting') if active else _tr('暂无数据', 'No data')), unit_size, align=center)
        text(QRectF(ring.center().x()-31, bar_y+8, 62, 17), f'0 — {scale}+', 12 if T.DARK else 11, T.C_TEXT2, align=center)

        # Independent presence clock, never inferred from application runtime.
        y = height-49
        p.setPen(QPen(QColor(T.C_BORDER), 1)); p.drawLine(QPointF(0, y-5), QPointF(width, y-5))
        text(QRectF(0, y, half, 23), _tr('微休息', 'Microbreak'), 14, T.C_TEXT, 500)
        minutes, secs = divmod(self.break_remaining, 60)
        caption = _tr(f'{minutes:02}:{secs:02} 后提醒', f'In {minutes:02}:{secs:02}')
        if micro:
            caption = _tr('休息提醒中', 'Break reminder active')
        elif self.paused:
            caption = _tr('提醒已暂停', 'Alerts paused')
        elif not self.running or not self.present:
            caption = _tr('等待在场检测', 'Waiting for presence')
        text(QRectF(half, y, width-half, 23), caption, 13, align=Qt.AlignmentFlag.AlignRight)
        track(QRectF(0, y+28, width, 5), 1. if micro else self.break_progress, T.BRAND if micro else T.CONTROL_FOCUS)
        p.end()
