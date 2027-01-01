"""Recent completed minute buckets, with explicit window and accessible values."""
import math

from PyQt6.QtWidgets import QWidget, QToolTip
from PyQt6.QtCore import QEvent, Qt, QRectF
from PyQt6.QtGui import QPainter, QColor, QFontMetricsF, QPen

import theme as T
import config
from widgets.time_bubble_chart import _blend, _color, _scale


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
        self.setAccessibleDescription(self._tr('左右方向键查看各分钟数值。', 'Use left and right arrows to inspect minute values.'))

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
            self._selected = -1
            QToolTip.hideText()
            self.update()

    def setWindow(self, minutes=None):
        if minutes not in (None, 15, 30, 60):
            raise ValueError('minutes must be None, 15, 30, or 60')
        self._window = minutes
        self._selected = -1
        QToolTip.hideText()
        self.update()

    def windowMinutes(self):
        return self._window or (15 if len(self._data) <= 15 else 30 if len(self._data) <= 30 else 60)

    def _visible(self):
        return self._data[-self.windowMinutes():]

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
    def _tile_label(value, window):
        if window == 15:
            return f'{value:.1f}'.removesuffix('.0')
        return str(math.floor(value + .5))

    def _label(self, index):
        data = self._visible()
        ago = len(data) - 1 - index
        when = self._tr('最新完整分钟', 'Latest completed minute') if ago == 0 else self._tr(
            f'最新完整分钟前 {ago} 分钟', f'{ago} min before the latest completed minute')
        return when + self._tr(f' · {data[index]:g} 次/分', f' · {data[index]:g} blinks/min')

    def _show_value(self, index):
        self._selected = index
        data = self._visible()
        if 0 <= index < len(data) and data[index] is not None:
            label = self._label(index)
            # Exact values stay inline in the footer, never in a hover window.
            QToolTip.hideText()
            self.setAccessibleDescription(label)
        else:
            QToolTip.hideText()
        self.update()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            QToolTip.hideText()
            event.accept()
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            data = self._visible()
            tiles = self._tiles()
            offset = len(tiles) - len(data)
            index = next((i for i, value in enumerate(data)
                          if value is not None and tiles[offset + i].contains(event.position())), -1)
            self._show_value(index)
        super().mousePressEvent(event)

    def leaveEvent(self, event):
        self._show_value(-1)
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        valid = [i for i, value in enumerate(self._visible()) if value is not None]
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End) and valid:
            if event.key() == Qt.Key.Key_Home:
                index = valid[0]
            elif event.key() == Qt.Key.Key_End or self._selected not in valid:
                index = valid[-1]
            else:
                step = -1 if event.key() == Qt.Key.Key_Left else 1
                index = valid[max(0, min(len(valid) - 1, valid.index(self._selected) + step))]
            self._show_value(index)
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        self._show_value(-1)
        super().focusOutEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tiles = self._tiles()
        data = self._visible()
        window = self.windowMinutes()
        offset = window-len(data)
        p.setFont(T.tabular_font(14 if window == 15 else 12, 600))
        metrics = QFontMetricsF(p.font(), self)
        card = QColor(T.C_CARD)
        amount = (.20 if T.DARK else .27) if window == 15 else (.23 if T.DARK else .36)
        for slot, rect in enumerate(tiles):
            index = slot-offset
            value = data[index] if 0 <= index < len(data) else None
            selected = index == self._selected and value is not None
            radius = min(8, rect.width()/3)
            if value is None:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(T.CONTROL_BORDER), 1))
            else:
                ink = _color(value, 16)
                p.setBrush(_blend(card, ink, amount))
                p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(rect, radius, radius)
            if selected:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(T.BRAND), 1.5))
                p.drawRoundedRect(rect, radius, radius)
            if value is not None:
                label = self._tile_label(value, window)
                tint = .32 if T.DARK else .12 if window == 15 else 0.
                p.setPen(_blend(T.C_TEXT, ink, tint))
                # Fit only an unusually wide reading, never hide its neighbours.
                width = metrics.horizontalAdvance(label)
                if width > rect.width() - 4:
                    p.save()
                    p.translate(rect.center())
                    p.scale(max(1, rect.width() - 4) / width, 1)
                    p.drawText(QRectF(-width/2, -rect.height()/2, width, rect.height()),
                               Qt.AlignmentFlag.AlignCenter, label)
                    p.restore()
                else:
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        p.setFont(T.tabular_font(12))
        p.setPen(QColor(T.C_TEXT2))
        plot = QRectF(self.rect())
        footer_y = tiles[-1].bottom() + (5 if window == 60 else 8)
        available=any(value is not None for value in data)
        p.drawText(QRectF(plot.left()+3,footer_y,180,18),Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self._tr(f'前 {window-1} 分钟',f'{window-1} min earlier') if available else '')
        selected = 0 <= self._selected < len(data) and data[self._selected] is not None
        ago = len(data)-1-self._selected
        when = self._tr('最新分钟', 'Latest minute') if ago == 0 else self._tr(f'前 {ago} 分钟', f'{ago} min ago')
        detail = (when + f' · {data[self._selected]:.1f}' + self._tr(' 次/分', ' /min')) if selected else (
            self._tr('最新完整分钟','Latest completed minute') if available else self._tr('等待第一分钟的有效记录','Waiting for the first valid minute'))
        p.drawText(QRectF(plot.right()-243,footer_y,240,18),Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,detail)
        if available:
            # Compact key avoids an axis while explaining both colour and gaps.
            low = self._tr('低频', 'Lower')
            high = self._tr('高频', 'Higher')
            missing = self._tr('无记录', 'No record')
            fm = p.fontMetrics()
            # One centered key with a real sample of the hollow minute cell.
            low_w = fm.horizontalAdvance(low)
            high_w = fm.horizontalAdvance(high)
            blank_w = fm.horizontalAdvance(missing)
            key_w = low_w + 10 + 72 + 10 + high_w + 20 + 14 + 6 + blank_w
            x = plot.center().x() - key_w / 2 + low_w + 10
            p.drawText(QRectF(x-60,footer_y,50,18),Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       low)
            p.setBrush(_scale(x, x+72));p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(x,footer_y+6,72,6),3,3)
            p.setPen(QColor(T.C_TEXT2))
            p.drawText(QRectF(x+82,footer_y,high_w+2,18),Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       high)
            outline_x = x + 82 + high_w + 20
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(T.C_TEXT3), 1))
            p.drawRoundedRect(QRectF(outline_x, footer_y+4, 14, 10), 3, 3)
            p.setPen(QColor(T.C_TEXT2))
            p.drawText(QRectF(outline_x+20, footer_y, blank_w+2, 18),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, missing)
        p.end()
