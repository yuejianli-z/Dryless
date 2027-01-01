"""Recent completed minute buckets, with explicit window and accessible values."""
import math

from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import QEvent, Qt, QRectF
from PyQt6.QtGui import QPainter, QColor, QFontMetricsF, QPen

import theme as T
import config
from widgets.time_bubble_chart import _color, _rate_text, _scale, rate_label


class TrendChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []
        self._window = None
        self._selected = -1
        self.setMinimumHeight(72)
        self.setMouseTracking(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(self._tr('逐分钟眨眼频率', 'Minute-by-minute blink frequency'))
        self._show_value(-1)

    @staticmethod
    def _tr(zh, en):
        return zh if config.LANGUAGE == 'zh' else en

    def setData(self, data):
        values = []
        for value in data:
            try:
                value = float(value)
                values.append(value if math.isfinite(value) and value >= 0 else None)
            except (TypeError, ValueError):
                values.append(None)
        values = values[-60:]
        if values != self._data:
            self._data = values
            self._show_value(-1)

    def setWindow(self, minutes=None):
        if minutes not in (None, 15, 30, 60):
            raise ValueError('minutes must be None, 15, 30, or 60')
        self._window = minutes
        self._show_value(-1)

    def windowMinutes(self):
        return self._window or (15 if len(self._data) <= 15 else 30 if len(self._data) <= 30 else 60)

    def _visible(self):
        # Paint, keyboard and pointer all use the same slot numbers. The last
        # slot is always the latest completed minute, even with a short history.
        window = self.windowMinutes()
        values = self._data[-window:]
        return [None] * (window - len(values)) + values

    def _tiles(self):
        """One chronological grid shared by painting, clicking and keyboard selection."""
        window = self.windowMinutes()
        columns = min(window, 30)
        rows = window // columns
        gap = 7 if columns == 15 else 4
        step = self.width() / columns
        top, height = (3, 20) if rows == 2 else (8, min(38, self.height() - 38))
        return [QRectF((slot % columns) * step + gap / 2,
                       top + (slot // columns) * (height + gap),
                       max(1, step - gap), height) for slot in range(window)]

    @staticmethod
    def _tile_label(value, width, metrics):
        if width >= 18:
            label = rate_label(value).removesuffix('.0')
            if metrics.horizontalAdvance(label) <= width - 3:
                return label
        return '<1' if 0 < value < .5 else str(math.floor(value + .5))

    def _label(self, slot):
        value = self._visible()[slot]
        ago = self.windowMinutes() - 1 - slot
        when = self._tr('最新完整分钟', 'Latest minute') if ago == 0 else self._tr(
            f'前 {ago} 分钟', f'{ago} min earlier')
        reading = (self._tr('无记录', 'No record') if value is None else
                   rate_label(value) + self._tr(' 次/分', ' /min'))
        return f'{when} · {reading}'

    def _show_value(self, index):
        self._selected = index if 0 <= index < self.windowMinutes() else -1
        self.setAccessibleDescription(self._label(index) if self._selected >= 0 else
                                      self._tr('左右方向键查看各分钟数值。', 'Use left and right arrows to inspect minute values.'))
        self.update()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = next((i for i, rect in enumerate(self._tiles())
                          if rect.contains(event.position())), -1)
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
            index = last if self._selected < 0 else max(0, min(last, self._selected + step))
        elif last == 59 and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            column = self._selected % 30 if self._selected >= 0 else 29
            index = column if key == Qt.Key.Key_Up else column + 30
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
        window = self.windowMinutes()
        # Choose one size for the entire grid, including both rows. With 30
        # columns a typical 952 px chart has 27.7 px per cell for e.g. 12.1.
        size = 14 if window == 15 else (12 if tiles[0].width() >= 30 else 11)
        p.setFont(T.tabular_font(size, 600))
        metrics = QFontMetricsF(p.font(), self)
        for slot, (rect, value) in enumerate(zip(tiles, data)):
            radius = min(8, rect.width()/3)
            if value is None:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(T.CONTROL_BORDER), 1))
            else:
                p.setBrush(_color(value))
                p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(rect, radius, radius)
            if slot == self._selected:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(T.C_TEXT), 1.5))
                p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), radius + 1, radius + 1)
            if value is not None:
                label = self._tile_label(value, rect.width(), metrics)
                p.setPen(_rate_text(value))
                # Fit only an unusually wide reading, never hide its neighbours.
                width = metrics.horizontalAdvance(label)
                if width > rect.width() - 3:
                    p.save()
                    p.translate(rect.center())
                    p.scale(max(1, rect.width() - 3) / width, 1)
                    p.drawText(QRectF(-width/2, -rect.height()/2, width, rect.height()),
                               Qt.AlignmentFlag.AlignCenter, label)
                    p.restore()
                else:
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        footer_y = tiles[-1].bottom() + (5 if window == 60 else 8)
        self._draw_footer(p, footer_y, any(v is not None for v in data))
        p.end()

    def _draw_footer(self, p, y, available):
        p.setFont(T.tabular_font(12))
        p.setPen(QColor(T.C_TEXT2))
        fm = QFontMetricsF(p.font(), self)
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        if self._selected >= 0:
            detail = self._label(self._selected)
        elif available:
            detail = self._tr('最新完整分钟', 'Latest completed minute')
        else:
            detail = self._tr('等待第一分钟的有效记录', 'Waiting for the first valid minute')
        detail = fm.elidedText(detail, Qt.TextElideMode.ElideMiddle, max(0, self.width() - 6))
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

        # Keep the key centered unless the inline detail needs some of its space.
        low, high = '0', self._tr('20+ 次/分', '20+ /min')
        missing = self._tr('无记录', 'No record')
        low_w, high_w, blank_w = (math.ceil(fm.horizontalAdvance(s)) + 1 for s in (low, high, missing))
        fixed = low_w + 10 + 10 + high_w + 20 + 14 + 6 + blank_w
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
        p.drawRoundedRect(QRectF(x, y + 4, 14, 10), 3, 3)
        p.setPen(QColor(T.C_TEXT2))
        p.drawText(QRectF(x + 20, y, blank_w, 18), align, missing)
