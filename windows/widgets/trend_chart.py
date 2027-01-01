"""Recent completed minute buckets, with explicit window and accessible values."""
import math

from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QPainter, QColor, QFontMetricsF, QPen

import theme as T
import config
from widgets.time_bubble_chart import _color, _scale, rate_label


class TrendChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []
        self._samples = []
        self._times = []
        self._window = None
        self._selected = -1
        self._hovered = -1
        self.setMinimumHeight(78)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.retranslate()

    def retranslate(self):
        self.setAccessibleName(self._tr('逐分钟眨眼频率', 'Minute-by-minute blink frequency'))
        self._refresh_detail()

    @staticmethod
    def _tr(zh, en):
        return zh if config.LANGUAGE == 'zh' else en

    def sizeHint(self):
        return QSize(808, 116)

    def setData(self, data, *, samples=None, times=None):
        """Rates and optional (blinks, valid seconds) and HH:mm metadata, oldest first."""
        values = []
        for value in data:
            try:
                value = float(value)
                values.append(value if math.isfinite(value) and value >= 0 else None)
            except (TypeError, ValueError):
                values.append(None)
        count = len(values)
        values = values[-60:]

        def metadata(items):
            items = list(items) if items is not None else []
            return (items[:count] + [None] * max(0, count - len(items)))[-60:]

        samples = metadata(samples)
        stamps = metadata(times)
        if (values, samples, stamps) != (self._data, self._samples, self._times):
            self._data, self._samples, self._times = values, samples, stamps
            self._show_value(-1)

    def setWindow(self, minutes=None):
        if minutes not in (None, 15, 30, 60):
            raise ValueError('minutes must be None, 15, 30, or 60')
        self._window = minutes
        self._show_value(-1)

    def windowMinutes(self):
        return self._window or (15 if len(self._data) <= 15 else 30 if len(self._data) <= 30 else 60)

    def _visible(self, series=None):
        # Paint, keyboard and pointer all use the same slot numbers. The last
        # slot is always the latest completed minute, even with a short history.
        window = self.windowMinutes()
        values = (self._data if series is None else series)[-window:]
        return [None] * (window - len(values)) + values

    def _tiles(self):
        """One full-width, chronological row. Columns include their number below."""
        window = self.windowMinutes()
        step = self.width() / window
        return [QRectF(slot * step, 0, step, self.height() - 22) for slot in range(window)]

    def _ceiling(self):
        # Always use the same scale when inspecting fewer than 60 minutes.
        return max(30., max((v for v in self._data if v is not None), default=0.))

    def _baseline(self):
        return self.height() - 48

    def _caps(self, tiles=None):
        tiles = self._tiles() if tiles is None else tiles
        bottom = self._baseline()
        ceiling = self._ceiling()
        width = min(15., tiles[0].width() * .6)
        return [None if value is None else
                QRectF(rect.center().x() - width / 2, bottom - (bottom - 6) * (value / ceiling) - 2, width, 4)
                for rect, value in zip(tiles, self._visible())]

    @staticmethod
    def _tile_label(value, width, metrics):
        if width >= 18:
            label = rate_label(value).removesuffix('.0')
            if metrics.horizontalAdvance(label) <= width - 2.5:
                return label
        return '<1' if 0 < value < .5 else str(math.floor(value + .5))

    def _label(self, slot):
        value = self._visible()[slot]
        ago = self.windowMinutes() - 1 - slot
        when = self._visible(self._times)[slot] or (
            self._tr('最新完整分钟', 'Latest minute') if ago == 0 else self._tr(
                f'前 {ago} 分钟', f'{ago} min earlier'))
        reading = (self._tr('无记录', 'No record') if value is None else
                   rate_label(value) + self._tr(' 次/分', ' /min'))
        parts = [when, reading]
        sample = self._visible(self._samples)[slot]
        if sample is not None and value is not None:
            count, seconds = sample
            parts.append(self._tr(f'{count:g} 次', f'{count:g} blink' if count == 1 else f'{count:g} blinks'))
            parts.append(self._tr(f'{int(seconds)} 秒有效', f'{int(seconds)} s valid'))
        return ' · '.join(parts)

    def _active(self):
        if self._hovered >= 0:
            return self._hovered
        return self._selected if self._selected >= 0 else self.windowMinutes() - 1

    def _show_value(self, index):
        self._hovered = -1
        self._selected = index if 0 <= index < self.windowMinutes() else -1
        self._refresh_detail()

    def _refresh_detail(self):
        self._detail = (self._label(self._active()) if self._data or self._selected >= 0 or self._hovered >= 0
                        else self._tr('等待第一分钟的有效记录', 'Waiting for the first valid minute'))
        self.setAccessibleDescription(self._detail)
        self.update()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            event.accept()
            return True
        return super().event(event)

    def _hit(self, pos):
        if not (0 <= pos.y() < self.height() - 22 and 0 <= pos.x() < self.width()):
            return -1
        # Use the exact drawn left edges for boundary hits on fractional columns.
        last = self.windowMinutes() - 1
        step = self.width() / (last + 1)
        slot = min(int(pos.x() / step), last)
        if slot * step > pos.x():
            return slot - 1
        return slot + 1 if slot < last and (slot + 1) * step <= pos.x() else slot

    def mouseMoveEvent(self, event):
        index = self._hit(event.position())
        if event.buttons() & Qt.MouseButton.LeftButton and index >= 0:
            if self._selected != index or self._hovered >= 0:
                self._show_value(index)
        elif index != self._hovered:
            self._hovered = index
            self._refresh_detail()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hovered >= 0:
            self._hovered = -1
            self._refresh_detail()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._hit(event.position())
            self._show_value(index)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        last = self.windowMinutes() - 1
        key = event.key()
        if key == Qt.Key.Key_Escape:
            index = -1
        elif key == Qt.Key.Key_Home:
            index = 0
        elif key == Qt.Key.Key_End:
            index = last
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if key == Qt.Key.Key_Left else 1
            index = max(0, min(last, self._active() + step))
        else:
            super().keyPressEvent(event)
            return
        self._show_value(index)
        event.accept()

    def focusOutEvent(self, event):
        self._show_value(-1)
        super().focusOutEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tiles = self._tiles()
        data = self._visible()
        active = self._active()
        pitch = tiles[0].width()
        bottom = self._baseline()
        ink = '#FFFFFF' if T.DARK else '#000000'
        for division in range(4):
            y = bottom - (bottom - 6) * division / 3
            pen = QPen(T.qc_alpha(ink, 23 if division else 33), .7)
            if division:
                pen.setDashPattern([3, 6])
            p.setPen(pen)
            p.drawLine(QPointF(0, y), QPointF(self.width(), y))

        size = 10 if pitch < 18 else 11 if pitch < 30 else 12 if pitch < 45 else 14
        p.setFont(T.tabular_font(size, 500))
        metrics = QFontMetricsF(p.font(), self)
        for slot, (tile, cap, value) in enumerate(zip(tiles, self._caps(tiles), data)):
            x = tile.center().x()
            selected = slot == active and (bool(self._data) or self._hovered >= 0 or self._selected >= 0)
            if cap is not None:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(T.qc_alpha(ink, 87 if selected else 48))
                p.drawRoundedRect(QRectF(cap.left(), cap.top(), cap.width(), bottom + 2 - cap.top()), 2, 2)
            if selected:
                rule = QPen(T.qc_alpha(ink, 69), 1)
                rule.setDashPattern([2, 3])
                p.setPen(rule)
                p.drawLine(QPointF(x, 0), QPointF(x, bottom + 5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(T.qc_alpha(ink, 242 if self.hasFocus() else 166), 1))
                if cap is not None:
                    extension = max(0., min(1.6, (pitch - cap.width()) / 2 - .55))
                    p.drawRoundedRect(cap.adjusted(-extension, -1.6, extension, 1.6), 3.6, 3.6)
                else:
                    radius = max(0., min(5.8, pitch / 2 - .6))
                    p.drawEllipse(QPointF(x, bottom), radius, radius)
            if cap is None:
                radius = (3.35 if pitch >= 20 else 2.45) + (.65 if selected else 0)
                p.setPen(QPen(T.qc_alpha(ink, 140), 1.15))
                p.setBrush(QColor(T.C_CARD))
                p.drawEllipse(QPointF(x, bottom), radius, radius)
                continue
            p.setBrush(_color(value))
            p.setPen(Qt.PenStyle.NoPen if T.DARK else QPen(T.qc_alpha(ink, 51), .8))
            p.drawRoundedRect(cap, 2, 2)

            # One baseline for all readings. Compress only an integer that
            # still exceeds its column, never its neighbours or the plot.
            label = self._tile_label(value, pitch, metrics)
            p.setPen(QColor(T.C_TEXT if selected else T.C_TEXT2))
            width = metrics.horizontalAdvance(label)
            available = max(1., pitch - 2.5)
            rect = QRectF(tile.x(), bottom + 9, pitch, 18)
            if width > available:
                p.save()
                p.translate(rect.center())
                p.scale(available / width, 1)
                p.drawText(QRectF(-width / 2, -9, width, 18), Qt.AlignmentFlag.AlignCenter, label)
                p.restore()
            else:
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        self._draw_footer(p, self.height() - 18, any(v is not None for v in data))
        p.end()

    def _draw_footer(self, p, y, available):
        p.setFont(T.tabular_font(12))
        p.setPen(QColor(T.C_TEXT2))
        fm = QFontMetricsF(p.font(), self)
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        detail = fm.elidedText(self._detail, Qt.TextElideMode.ElideMiddle, max(0, self.width() - 6))
        detail_w = math.ceil(fm.horizontalAdvance(detail)) + 1
        right = self.width() - 3 - detail_w
        p.drawText(QRectF(right, y, detail_w, 18), align, detail)
        if not available:
            return

        age = self.windowMinutes() - 1
        start = self._tr(f'前 {age} 分钟', f'{age} min earlier')
        start_w = math.ceil(fm.horizontalAdvance(start)) + 1
        if right < start_w + 15:
            return
        p.drawText(QRectF(3, y, start_w, 18), align, start)

        # Reserve one detail column across all slots so the key stays still
        # when moving between a missing minute and a fully measured one.
        if any(self._samples):
            sample = self._tr('00:00 · 000.0 次/分 · 000 次 · 00 秒有效',
                              '00:00 · 000.0 /min · 000 blinks · 00 s valid')
            if not all(self._times):
                sample = start + sample[5:]
        else:
            sample = self._tr('最新完整分钟 · 000.0 次/分', '59 min earlier · 000.0 /min')
        reserved = math.ceil(fm.horizontalAdvance(sample)) + 1
        if self.width() >= 700:
            right = min(right, self.width() - 3 - reserved)
        low, high = '0', self._tr('20+ 次/分', '20+ /min')
        missing = self._tr('无记录', 'No record')
        low_w, high_w, blank_w = (math.ceil(fm.horizontalAdvance(s)) + 1 for s in (low, high, missing))
        fixed = low_w + 10 + 10 + high_w + 20 + 8 + 6 + blank_w
        left = 3 + start_w + 12
        right -= 12
        bar = min(170, right - left - fixed)
        if bar < 36:
            return
        key_w = fixed + bar
        x = min(right - key_w, max(left, (self.width() - key_w) / 2))
        p.drawText(QRectF(x, y, low_w, 18), align, low)
        x += low_w + 10
        p.setBrush(_scale(x, x + bar))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(x, y + 6, bar, 6), 3, 3)
        x += bar + 10
        p.setPen(QColor(T.C_TEXT2))
        p.drawText(QRectF(x, y, high_w, 18), align, high)
        x += high_w + 20
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(T.C_TEXT3), 1))
        p.drawEllipse(QPointF(x + 4, y + 9), 3.5, 3.5)
        p.setPen(QColor(T.C_TEXT2))
        p.drawText(QRectF(x + 14, y, blank_w, 18), align, missing)
