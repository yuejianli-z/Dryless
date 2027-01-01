"""Compact live instruments; real values, common frequency colours, no hover popups."""
import math
from time import monotonic
from PyQt6.QtCore import Qt, QRectF, QPointF, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen, QFontMetricsF
from PyQt6.QtWidgets import QWidget, QSizePolicy
import config
import theme as T
from microbreak import PRESENCE_SECONDS
from widgets.time_bubble_chart import _color, rate_label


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
    # One foreground notification normally arrives every 50–70 ms. Never
    # advance indefinitely if the camera thread stalls between notifications.
    _MAX_LEAD = .10
    _FRAME_MS = 50
    _RATE_INTERVAL = .5
    _RING_DURATION = .2
    _RING_SCALE = 40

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
        self._elapsed_key = None
        self._fonts = {}
        self._number_metrics = {}
        self._clock = QTimer(self)
        self._clock.setTimerType(Qt.TimerType.PreciseTimer)
        self._clock.setInterval(self._FRAME_MS)
        self._clock.timeout.connect(self._tick_elapsed)
        self._anchor = None
        self._last_painted = 0.
        self._display_rate = None
        self._ring_color = None
        self._next_rate_update = 0.
        self._ring_transition = None
        self._ring_clock = QTimer(self)
        self._ring_clock.setTimerType(Qt.TimerType.PreciseTimer)
        self._ring_clock.setInterval(self._FRAME_MS)
        self._ring_clock.timeout.connect(self._tick_ring)

    def hideEvent(self, event):
        self._clock.stop()
        self._anchor = None
        self._last_painted = 0.
        self._stop_ring()
        self._next_rate_update = 0.
        self._sync_rate(hidden=True)
        super().hideEvent(event)

    def _stop_ring(self):
        self._ring_clock.stop()
        self._ring_transition = None

    def _arc_value(self, now):
        target = min(self._RING_SCALE, self._display_rate or 0.)
        if self._ring_transition is None:
            return target
        start, previous = self._ring_transition
        t = min(1., max(0., (now - start) / self._RING_DURATION))
        return previous + (target - previous) * t * (2 - t)

    def _tick_ring(self):
        if not self.isVisible() or self.window().isMinimized():
            self._stop_ring()
            return
        if self._ring_transition is None or monotonic() >= self._ring_transition[0] + self._RING_DURATION:
            self._stop_ring()
        half = self.width() // 2
        self.update(half, 0, self.width()-half, max(0, self.height()-54))

    def _sync_rate(self, hidden=False):
        # Keep the actual rolling calculation untouched. Only the visible
        # reading is sampled, and unavailable data clears it immediately.
        raw = self.rate
        # Keep a small positive rate distinct from a measured zero.
        target = raw if raw is None or 0 < raw < .1 else round(raw, 1)
        live = (not hidden and self.state.get('sample_time') is not None and self.isVisible()
                and not self.window().isMinimized())
        now = monotonic()
        if live and raw is not None and now < self._next_rate_update:
            return
        # Sample ink and text together. Two rates that display the same
        # tenth can still map to different colours in the minute strip.
        color = _color(raw) if raw is not None else None
        if not live or target is None:
            self._stop_ring()
            self._display_rate = target
            self._ring_color = color
            self._next_rate_update = 0.
            return
        if target == self._display_rate and color == self._ring_color:
            return
        previous = self._arc_value(now)
        animate = self._display_rate is not None and previous != min(self._RING_SCALE, target)
        self._display_rate = target
        self._ring_color = color
        self._next_rate_update = now + self._RATE_INTERVAL
        if animate:
            self._ring_transition = now, previous
            self._ring_clock.start()
        else:
            self._stop_ring()

    def _tick_elapsed(self):
        if self._anchor is None or not self.isVisible() or self.window().isMinimized():
            self._clock.stop()
            self._anchor = None
            return
        if monotonic() - self._anchor[0] >= self._MAX_LEAD:
            self._clock.stop()
        self._update_elapsed()

    def _update_elapsed(self):
        # Only the left column's elapsed number and progress track move.
        self.update(0, 0, self.width() // 2, max(0, self.height() - 54))

    def _shown_seconds(self, now):
        if self._anchor is None:
            return max(self._last_painted, self.state.get('no_blink', 0.))
        stamp, value = self._anchor
        return max(self._last_painted, value + min(self._MAX_LEAD, max(0., now - stamp)))

    def _sync_clock(self, state, ready, running, paused):
        # Display time only. Neither reminders nor the stored frequency ever
        # use this clock. A blink starts a new epoch on the *first* sample.
        stamp = state.get('sample_time')
        value = max(0., state.get('no_blink', 0.))
        previous = self.state.get('no_blink', 0.)
        reset = (value < previous or state.get('total') != self.state.get('total')
                 or (not value and self._anchor is None))
        if reset or not (ready and running) or paused or state.get('microbreak_active'):
            self._last_painted = 0.
        now = monotonic()
        if not (self.isVisible() and not self.window().isMinimized()
                and ready and running and not paused
                and not state.get('microbreak_active') and state.get('clock_running')
                and state.get('eye_state') == 'open' and state.get('measurement_valid')
                and state.get('face') and stamp is not None
                and 0 <= now - stamp < self._MAX_LEAD):
            self._clock.stop()
            self._anchor = None
            return
        if not reset and stamp == self.state.get('sample_time') and self._anchor is not None:
            return
        self._anchor = (now if reset and value == 0 else stamp, value)
        if not self._clock.isActive():
            self._clock.start()

    def setState(self, state, ready, running, paused, status=None):
        was_running = self._clock.isActive()
        self._sync_clock(state, ready, running, paused)
        self.state = dict(state)
        self.ready, self.running, self.paused = ready, running, paused
        presence = state.get('presence')
        self.present = presence in ('face', 'person') if presence is not None else bool(state.get('face'))
        self._sync_rate()
        value = self._display_rate
        # A blink can change the description without changing any painted value.
        description = _tr('最近 60 秒 ', 'Last 60 seconds ') + (
            rate_label(value) + ' /min' if value is not None else _tr('暂无数据', 'No data'))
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

        # Skip updates when neither the digits nor the sampled colour changed.
        key = (
            ready, running, paused, value, self._ring_color,
            self.present, state.get('alert_level'), state.get('microbreak_active'),
            self.break_remaining,
            config.NO_BLINK_ALERT_SEC, config.ALERT_INTERVAL_SEC, config.LANGUAGE, T.APPEARANCE,
        )
        elapsed = (state.get('no_blink'), state.get('reminder_elapsed'), state.get('total'))
        full = key != self._display_key
        redraw_time = (was_running != self._clock.isActive() or
                       (elapsed != self._elapsed_key and
                        (not self._clock.isActive() or not state.get('no_blink'))))
        self._display_key, self._elapsed_key = key, elapsed
        if not (full or redraw_time) or not self.isVisible() or self.window().isMinimized():
            return
        if full:
            self.update()
        else:
            self._update_elapsed()

    @property
    def rate(self):
        value = self.state.get('rolling_rate')
        return value if self.running and self.ready and value is not None and math.isfinite(value) else None

    @property
    def blink_progress(self):
        return self._progress(self._shown_seconds(monotonic()))

    def _progress(self, seconds):
        if not self.running or not self.ready or self.paused or self.state.get('microbreak_active'):
            return 0.
        threshold = max(1., config.NO_BLINK_ALERT_SEC + 2*config.ALERT_INTERVAL_SEC)
        # A short tracking gap freezes the bar on the same frame as the
        # digits. Older snapshots can carry an independent reminder value.
        elapsed = seconds if self.state.get('sample_time') is not None else self.state.get('reminder_elapsed', seconds)
        return min(1., max(0., elapsed)/threshold)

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
        diameter = min(half-10, body_height-30, 192)
        center_y = (body_height+22)/2
        heading_y = max(0., center_y - diameter/2 - 31)
        self._main_rect = QRectF(0, 0, width, body_height)
        self._break_rect = QRectF(0, height-53, width, 53)

        def text(rect, value, size=13, color=T.C_TEXT2, weight=400, align=Qt.AlignmentFlag.AlignLeft):
            key = (size, weight)
            if key not in self._fonts:
                self._fonts[key] = T.tabular_font(size, weight)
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
        damage = event.rect()
        elapsed_only = damage.right() < half + 12 and damage.bottom() < height - 54
        text(QRectF(0, heading_y, half, 22), _tr('持续睁眼', 'Eyes open'), 14, weight=500, align=center)
        seconds = self._shown_seconds(monotonic())
        level = int(self.state.get('alert_level', -1))
        micro = bool(self.state.get('microbreak_active')) and self.running and not self.paused
        active = self.running and self.ready
        accent = T.ALERT_LEVELS[min(2, level)]['c'] if active and not self.paused and not micro and level >= 0 else T.BRAND
        self._last_painted = seconds if active else 0.
        compact = diameter < 135
        numeral = 26 if compact else (34 if T.DARK else 32)
        # Both values, units and scales share baselines, even in the narrow mode.
        value_y = center_y - (29 if compact else 32)
        unit_y = center_y + (6 if compact else 10)
        unit_size = 13 if T.DARK and not compact else 12
        def reading(cx, value, *, rate=False):
            if value is None:
                text(QRectF(cx-half/2, value_y, half, 42), '—', numeral, T.C_TEXT, 500, center)
                return
            # Anchor the decimal to a two-digit template. Only move the
            # right edge when a long reading would hit the frame or arc.
            key = (numeral, self.devicePixelRatioF())
            if key not in self._number_metrics:
                metrics = QFontMetricsF(T.tabular_font(numeral, 500), self)
                self._number_metrics[key] = metrics, metrics.horizontalAdvance('00.0') / 2
            metrics, anchor = self._number_metrics[key]
            number = rate_label(value) if rate else f'{value:.1f}'
            limit = half / 2 - 3
            if rate:
                # At the top of the digits, the available chord is narrower
                # than the inner diameter. Leave 2 px clear of the 6 px rail.
                radius = diameter / 2 - 10
                top = center_y - (value_y + 21) + metrics.capHeight() / 2 + 1
                limit = math.sqrt(max(1., radius * radius - top * top))
            advance = metrics.horizontalAdvance(number) if len(number) > 4 else 2 * anchor
            if advance > 2 * limit:
                # Keep both baselines and the original precision, even at
                # minimum height or after many hours without a clock reset.
                p.save()
                p.translate(cx, 0)
                p.scale(2 * limit / advance, 1)
                text(QRectF(-advance/2, value_y, advance, 42), number, numeral, T.C_TEXT, 500, center)
                p.restore()
            else:
                right = max(anchor, advance - limit)
                text(QRectF(cx - limit, value_y, limit + right, 42), number, numeral, T.C_TEXT, 500,
                     Qt.AlignmentFlag.AlignRight)

        reading(half / 2, seconds if active else None)
        text(QRectF(0, unit_y, half, 18), _tr('秒', 'seconds'), unit_size, align=center)
        bar_y = round(min(body_height-23, center_y + max(32., diameter*.30)))
        track(QRectF(0, bar_y, half, 5), self._progress(seconds), accent)
        last = max(1., config.NO_BLINK_ALERT_SEC+2*config.ALERT_INTERVAL_SEC)
        ticks = [config.NO_BLINK_ALERT_SEC+i*config.ALERT_INTERVAL_SEC for i in range(3)]
        centers = [min(half-16, max(16, half*v/last)) for v in ticks]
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
                text(QRectF(centers[i]-16, bar_y+8, 32, 17), f'{value:g}s',
                     12 if T.DARK else 11, accent if highlight else T.C_TEXT2,
                     500 if highlight else 400, center)

        # No need to lay out the frequency ring or microbreak bar on an
        # elapsed-only tick. Qt may merge this region with larger updates.
        if elapsed_only:
            p.end()
            return

        # Arc is a frequency scale, not a progress/health percentage.
        ring = QRectF(half+24+(half-diameter)/2, center_y-diameter/2, diameter, diameter)
        text(QRectF(half+24, heading_y, half, 22), _tr('最近 60 秒', 'Last 60 seconds'), 14, weight=500, align=center)
        value = self._display_rate
        arc = self._arc_value(monotonic())
        scale = self._RING_SCALE
        self._ring_rect, self._ring_scale = ring, scale
        pen = QPen(rail, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
        path = ring.adjusted(5, 5, -5, -5)
        p.drawArc(path, 225*16, -270*16)
        if self._ring_color is not None:
            pen.setColor(self._ring_color)
            p.setPen(pen)
            span = round(-270*16*arc/scale)
            if span:
                p.drawArc(path, 225*16, span)
            else:
                # A measured zero has a round cap at 225°. Missing data has none.
                offset = path.width() / (2 * math.sqrt(2))
                p.drawPoint(path.center() + QPointF(-offset, offset))
        reading(ring.center().x(), value, rate=True)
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
        progress = 1. if micro else (PRESENCE_SECONDS-self.break_remaining)/PRESENCE_SECONDS
        track(QRectF(0, y+28, width, 5), progress, T.BRAND if micro else T.CONTROL_FOCUS)
        p.end()
