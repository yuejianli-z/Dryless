"""Native, accessible time bubbles for historical recorded minute buckets.

Frequency is a visual reference, never a medical health classification. Bubble
area is proportional to recorded minutes, including minutes with zero blinks.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from datetime import timedelta
from functools import lru_cache

from PyQt6.QtCore import QEvent, Qt, QPointF, QRectF, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QScrollArea, QFrame, QSizePolicy, QLabel

import config
import theme as T


def rate_label(value):
    """Never display a positive average as zero at one decimal place."""
    return '<0.1' if 0 < value < .05 else f'{value:.1f}'


# Shared by the minute strip, rate ring and history. Only the ink saturates
# at 20. The rate, ring length, chart axis and reminders are independent.
_STOPS = (
    (0, "#A63E53"), (1, "#D66772"), (3, "#EE686B"), (4.5, "#F57D5D"),
    (6, "#F79C48"), (7.5, "#F8BA49"), (9, "#F6D45C"), (11, "#D2DD5D"),
    (12, "#A2D86D"), (15, "#65CB91"), (20, "#4BB9AF"),
)
_RATES = tuple(rate for rate, _ in _STOPS)
_RGB = tuple(QColor(hex_color).getRgb()[:3] for _, hex_color in _STOPS)
_COLOR_LIMIT = _RATES[-1]


def _font(size=12):
    return T.ui_font(size)


def _blend(a, b, amount):
    amount = min(1., max(0., amount))
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * amount) for x, y in zip(
        (a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()))))


@lru_cache(maxsize=512)
def _rate_rgb(value):
    rate = max(0., min(float(value), _COLOR_LIMIT))
    i = bisect_left(_RATES, rate)
    if rate == _RATES[i]:
        return _RGB[i]
    fraction = (rate - _RATES[i-1]) / (_RATES[i] - _RATES[i-1])
    return tuple(int(a + (b-a) * fraction + .5) for a, b in zip(_RGB[i-1], _RGB[i]))


def _color(value):
    return QColor(*_rate_rgb(value))


@lru_cache(maxsize=256)
def _digit_ink(rgb):
    channels = (v/255 for v in rgb)
    luminance = sum(weight * (c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4)
                    for c, weight in zip(channels, (.2126, .7152, .0722)))
    if luminance >= .23:
        return "#211A16"
    return "#FFFFFF" if luminance < .17913 else "#000000"


def _rate_text(value):
    return QColor(_digit_ink(_rate_rgb(value)))


def _scale(start, end):
    gradient = QLinearGradient(start, 0, end, 0)
    for rate in _RATES:
        gradient.setColorAt(rate / _COLOR_LIMIT, _color(rate))
    return gradient


class TimeBubbleChart(QWidget):
    """Chart plus legends. Times must be consistently naive or aware datetimes.

    ``periodClicked`` emits the original point dict; the parent owns drilling.
    Empty periods should be included in points to retain missing observations.
    ``axis_max`` can stabilize the frequency scale across grain changes.
    """
    periodClicked = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._language = None
        self._points = []
        self._grain = "day"
        self._mean = None
        self._reference = 16.
        self._axis_max = 30.
        self._max_minutes = 480.
        self._radius_max = 17.
        self._legend_values = [60, 180, 360]
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.scroll = QScrollArea(self)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        # Override main.py's global zero-height horizontal scrollbar rule locally.
        self.scroll.horizontalScrollBar().setStyleSheet(
            "QScrollBar:horizontal { height: 10px; background: " + T.C_SURFACE + "; border: none; margin: 0; }"
            "QScrollBar::handle:horizontal { background: " + T.CONTROL_BORDER + "; min-width: 28px; border-radius: 4px; }"
            "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }"
            "QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }")
        self.canvas = _BubbleCanvas(self)
        self.scroll.setWidget(self.canvas)
        # QScrollArea.setWidget enables auto-fill; preserve the parent card surface.
        self.canvas.setAutoFillBackground(False)
        self.scroll.viewport().setAutoFillBackground(False)
        layout.addWidget(self.scroll, 1)
        self.legend = _BubbleLegend(self)
        layout.addWidget(self.legend)
        # A permanent two-line readout keeps exact values available without
        # covering data or changing chart geometry on hover/keyboard selection.
        self.detail = QLabel(self)
        self.detail.setFont(_font())
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setFixedHeight(42)
        self.detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.detail.setStyleSheet(
            f"color: {T.C_TEXT2}; background: {T.C_SURFACE}; border: none; border-radius: {T.R_SM}px;")
        self.detail.setContentsMargins(10, 0, 10, 0)
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self._show_detail()
        self.setAccessibleName(self._tr("眨眼时间气泡图", "Blink frequency timeline"))

    def _tr(self, zh, en):
        return zh if (self._language or getattr(config, "LANGUAGE", "zh")) == "zh" else en

    def sizeHint(self):
        return QSize(800, 300)

    def set_language(self, language=None):
        self._language = language
        self.setAccessibleName(self._tr("眨眼时间气泡图", "Blink frequency timeline"))
        self.canvas.setAccessibleName(self._tr("气泡图，方向键选择，回车展开",
                                              "Timeline. Arrow keys select, Enter explores."))
        self.canvas.update()
        self.legend.update()
        self._show_detail(self.canvas._hovered)

    def set_data(self, points, grain, mean=None, reference=16.0, axis_max=None):
        if grain not in ("hour", "day", "week", "month"):
            raise ValueError("grain must be hour, day, week or month")
        self._points = sorted(list(points), key=lambda row: row["start"])
        self._grain = grain
        self._reference = max(.001, float(reference))
        valid = [row for row in self._points if self._valid(row)]
        minutes = sum(row["minutes"] for row in valid)
        if mean is None and minutes:
            # Use totals when supplied, otherwise correctly weight each average.
            mean = sum(row["total"] if row.get("total") is not None else
                       row["average"] * row["minutes"] for row in valid) / minutes
        self._mean = float(mean) if mean is not None and math.isfinite(float(mean)) else None
        padding = 1. if axis_max is not None else 1.12
        peak = max([30., self._reference * 1.2, float(axis_max or 0)] +
                   [float(row["average"]) * padding for row in valid] +
                   ([self._mean * padding] if self._mean is not None else []))
        step = 10 ** math.floor(math.log10(peak / 4))
        self._tick_step = next(unit * step for unit in (1, 2, 5, 10) if unit * step >= peak / 4)
        self._axis_max = math.ceil(peak / self._tick_step) * self._tick_step
        if axis_max is not None:
            self._axis_max = peak
        if peak == 30.:
            self._axis_max, self._tick_step = 30., 10.
        base, values = {
            "hour": (60, [15, 30, 60]),
            "day": (480, [60, 180, 360]),
            "week": (3360, [600, 1800, 3000]),
            "month": (14400, [1800, 5400, 10800]),
        }[grain]
        self._max_minutes = max(base, max((row["minutes"] for row in valid), default=0))
        # Sparse real histories still get an honest, useful area legend.
        maximum = max((row["minutes"] for row in valid), default=base)
        if maximum < values[0]:
            power = 10 ** max(0, math.floor(math.log10(max(1, maximum))) - 1)
            values = sorted(set(max(1, round(maximum * factor / power) * power)
                                for factor in (.25, .5, 1)))
            self._max_minutes = max(1, maximum, max(values))
        self._legend_values = values
        self.canvas._selected = -1
        self.canvas._hovered = -1
        self.canvas.unsetCursor()
        self.canvas._hits = []
        self.canvas.setMinimumWidth(max(0, len(self._points) * 24 + 85) if len(self._points) > 55 else 0)
        self.scroll.horizontalScrollBar().setValue(0)
        self.canvas.update()
        self.legend.update()
        self._show_detail()

    @staticmethod
    def _valid(row):
        avg = row.get("average")
        return row.get("minutes", 0) > 0 and avg is not None and math.isfinite(float(avg)) and avg >= 0

    def _radius(self, minutes):
        return math.sqrt(max(0, minutes) / self._max_minutes) * self._radius_max

    def _duration(self, minutes):
        duration, seconds = divmod(round(minutes * 60), 60)
        hours, remainder = divmod(duration, 60)
        if seconds and not hours:
            return self._tr((f"{remainder}分" if remainder else "") + f"{seconds}秒",
                            (f"{remainder}m " if remainder else "") + f"{seconds}s")
        if hours:
            return (f"{hours}小时" + (f"{remainder}分" if remainder else "")) if self._tr("zh", "en") == "zh" else (
                f"{hours}h" + (f" {remainder}m" if remainder else ""))
        return self._tr(f"{duration}分钟", f"{duration} min")

    def _period_label(self, row):
        start, end = row["start"], row["end"] - timedelta(microseconds=1)
        if self._grain == "hour":
            if start.tzinfo:
                # Show the offset on transition days, including the repeated hour.
                local_end = row["end"].astimezone(start.tzinfo)
                return f"{start:%Y-%m-%d %H:%M} — {local_end:%H:%M} (UTC{start.isoformat()[-6:]})"
            return f"{start:%Y-%m-%d %H:%M} — {row['end']:%H:%M}"
        if self._grain == "day":
            return f"{start:%Y-%m-%d}"
        return f"{start:%Y-%m-%d} — {end:%Y-%m-%d}"

    def _show_detail(self, index=-1):
        if index < 0:
            index = self.canvas._selected
        if index < 0:
            index = next((i for i in range(len(self._points) - 1, -1, -1)
                          if self._valid(self._points[i])), -1)
        if index < 0 or index >= len(self._points):
            self.detail.setText(self._tr("暂无记录", "No records yet"))
            self.detail.setAccessibleName(self.detail.text())
            return
        row = self._points[index]
        if not self._valid(row):
            reason = (self._tr("有效检测不足", "Insufficient tracking") if row.get("missing")
                      else self._tr("未记录", "No record"))
            self.detail.setText(self._period_label(row) + "   ·   " + reason)
            self.detail.setAccessibleName(self.detail.text())
            return
        rate = rate_label(row['average'])
        first = [self._period_label(row),
                 self._tr(f"平均 {rate} 次/分", f"Average {rate}/min"),
                 self._tr("记录 ", "Recorded ") + self._duration(row['minutes'])]
        second = []
        if row.get('total') is not None:
            unit = "blink" if row["total"] == 1 else "blinks"
            second.append(self._tr(f"眨眼 {row['total']:,} 次", f"{row['total']:,} {unit}"))
        if self._grain != 'hour':
            days = f"{row.get('recorded_days', 0)}/{row.get('calendar_days', 1)}"
            second.append(self._tr(f"记录 {days} 天", f"Days recorded {days}"))
        if row.get('partial'):
            second.append(self._tr("部分周期", "Partial period"))
        self.detail.setText("   ·   ".join(first + second))
        self.detail.setAccessibleName(self.detail.text())


class _BubbleCanvas(QWidget):
    def __init__(self, chart):
        super().__init__()
        self.chart = chart
        self._hits = []
        self._selected = -1
        self._hovered = -1
        self._mean_label_rect = None
        self._mean_label_fallback = False
        self.setMinimumHeight(136)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(chart._tr("气泡图，方向键选择，回车展开", "Timeline. Arrow keys select, Enter explores."))

    def paintEvent(self, event):
        c, rows = self.chart, self.chart._points
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(_font())
        # Header has enough clearance for a fallback label even when a large
        # bubble sits at the maximum frequency and extends above the plot.
        # Reserve a separate lane for hollow points. A genuine zero still sits
        # on the baseline and the largest circle must clear its date label.
        left, right, top, bottom = 48., self.width() - 25., 44., self.height() - 44.
        width, height = max(1., right - left), max(1., bottom - top)
        y = lambda value: bottom - value / c._axis_max * height
        p.fillRect(QRectF(left, y(20), width, y(15) - y(20)), QColor(T.CHART_BAND))
        guide = _blend(T.CHART_BAND, T.CHART_GUIDE, .72) if T.DARK else QColor(T.CHART_GUIDE)
        grid = _blend(T.C_CARD, T.C_BORDER, .72) if T.DARK else QColor(T.C_BORDER)
        p.setPen(QPen(guide, 1))
        for bound in (15, 20):
            p.drawLine(QPointF(left, y(bound)), QPointF(right, y(bound)))
        value = 0.
        while value <= c._axis_max:
            yy = y(value)
            if value not in (15, 20):
                p.setPen(QPen(grid, 1))
                p.drawLine(QPointF(left, yy), QPointF(right, yy))
            p.setPen(QColor(T.C_TEXT3))
            p.drawText(QRectF(0, yy - 9, left - 11, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{value:g}")
            value += c._tick_step if hasattr(c, "_tick_step") else 10.
        p.drawText(QRectF(left, 2, 400, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   c._tr("眨眼频率（次/分）", "Blink rate (blinks/min)"))
        self._hits = []
        self._mean_label_rect = None
        self._mean_label_fallback = False
        if not rows:
            p.setPen(QColor(T.C_TEXT2))
            p.drawText(QRectF(left, top, width, height), Qt.AlignmentFlag.AlignCenter,
                       c._tr("这个时间范围还没有记录", "No records in this time range"))
            return
        start, end = rows[0]["start"], rows[-1]["end"]
        seconds = max(1., (end - start).total_seconds())
        x = lambda row: left + (((row["start"] - start).total_seconds() +
                                (row["end"] - row["start"]).total_seconds() / 2) / seconds) * width
        centers = [x(row) for row in rows]
        # Fit neighboring circle areas, so a short final month does not shrink
        # every full month to the width of that partial period.
        present = [(centers[i], math.sqrt(row["minutes"] / c._max_minutes))
                   for i, row in enumerate(rows) if c._valid(row)]
        limits = [(b[0] - a[0]) * .88 / (a[1] + b[1])
                  for a, b in zip(present, present[1:]) if b[0] > a[0]]
        new_radius = min([17.] + limits)
        if abs(new_radius - c._radius_max) > .1:
            c._radius_max = new_radius
            c.legend.update()
        tick_every = max(1, math.ceil(len(rows) / max(1, width // (90 if c._grain == "month" else 75))))
        def date_label(row):
            dt = row.get("period_start", row["start"])
            return f"{dt:%H:%M}" if c._grain == "hour" else (
                f"{dt:%Y/%m}" if c._grain == "month" else f"{dt:%m/%d}")
        # Prioritize the final visible date over the penultimate tick, even
        # for partial periods considerably narrower than the others.
        fm = p.fontMetrics()
        last_width = fm.horizontalAdvance(date_label(rows[-1])) + 6
        last_start = min(centers[-1] - last_width / 2, self.width() - last_width)
        last_label_end = -1000
        for index, row in enumerate(rows):
            if index % tick_every and index != len(rows) - 1:
                continue
            label = date_label(row)
            xx, label_width = centers[index], fm.horizontalAdvance(label) + 6
            xx = min(xx, self.width()-label_width/2)
            if 0 < index < len(rows)-1 and xx + label_width/2 + 8 >= last_start:
                continue
            if xx - label_width / 2 <= last_label_end + 8:
                continue
            p.setPen(QColor(T.C_TEXT3))
            p.drawText(QRectF(xx - label_width / 2, bottom + 21, label_width, 18), Qt.AlignmentFlag.AlignCenter, label)
            last_label_end = xx + label_width / 2
        if c._mean is not None:
            yy = y(c._mean)
            mean_ink = _blend(T.C_TEXT3, T.C_CARD, .20) if T.DARK else QColor(T.C_TEXT3)
            pen = QPen(mean_ink, 1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
            pen.setDashPattern([5, 5])
            p.setPen(pen)
            p.drawLine(QPointF(left, yy), QPointF(right, yy))
        path = QPainterPath()
        previous = None
        for index, row in enumerate(rows):
            if not c._valid(row):
                previous = None
                # Keep missing periods off the zero line and out of the path.
                self._hits.append((index, QPointF(centers[index], bottom + 10), 3.5))
                continue
            point = QPointF(centers[index], y(row["average"]))
            if previous is not None and previous["end"] == row["start"]:
                path.lineTo(point)
            else:
                path.moveTo(point)
            previous = row
            self._hits.append((index, point, max(3., c._radius(row["minutes"]))))
        connector = _blend(T.CONTROL_BORDER, T.C_TEXT3, .27) if T.DARK else QColor(T.CONTROL_BORDER)
        p.setPen(QPen(connector, 1.25))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        for index, center, radius in self._hits:
            row = rows[index]
            active = index == self._hovered or (self.hasFocus() and index == self._selected)
            if not c._valid(row):
                p.setPen(QPen(QColor(T.C_TEXT2 if active else T.C_TEXT3), 1.5 if active else 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(center, radius, radius)
                continue
            color = _color(row["average"])
            # Keep the fill identical to the key. Only the outline conveys
            # partial coverage and selection.
            partial = row.get("partial")
            edge = QColor(T.C_TEXT2) if partial else _blend(color, T.C_TEXT, .10)
            pen = QPen(QColor(T.C_TEXT) if active else edge, 1.6 if active else 1.25 if partial else 1)
            if partial:
                pen.setDashPattern([3, 2])
            p.setPen(pen)
            p.setBrush(color)
            p.drawEllipse(center, radius, radius)
            if active:
                p.setPen(QPen(_blend(color, T.C_CARD, .38), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(center, max(6, radius) + 4, max(6, radius) + 4)
        if c._mean is not None:
            rate = rate_label(c._mean)
            labels = (f"本期记录平均 {rate}", f"Recorded average {rate}")
            label = c._tr(*labels)
            label_width = max(p.fontMetrics().horizontalAdvance(text) for text in labels) + 16
            plot = QRectF(left, top, width, height)
            visible_plot = plot.intersected(QRectF(self.visibleRegion().boundingRect()))
            if visible_plot.isEmpty():
                visible_plot = plot
            rect = QRectF(visible_plot.right() - label_width, 2, label_width, 20)
            self._mean_label_rect, self._mean_label_fallback = rect, True
            p.setPen(QColor(T.C_TEXT2))
            p.drawText(rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
        if not self._hits:
            p.setPen(QColor(T.C_TEXT2))
            p.drawText(QRectF(left, top, width, height), Qt.AlignmentFlag.AlignCenter,
                       c._tr("这个时间范围还没有记录", "No records in this time range"))

    def _hit(self, position):
        px, py = position.x(), position.y()
        best, nearest = -1, math.inf
        for index, point, radius in self._hits:
            dx = px - point.x()
            reach = max(radius + 3, 8)
            if abs(dx) > reach:
                continue
            dy = py - point.y()
            distance = dx * dx + dy * dy
            if distance <= reach * reach and distance < nearest:
                best, nearest = index, distance
        return best

    def mouseMoveEvent(self, event):
        index = self._hit(event.position())
        if index != self._hovered:
            self._hovered = index
            self.update()
            drill = index >= 0 and self.chart._grain != "hour" and self.chart._valid(self.chart._points[index])
            self.setCursor(Qt.CursorShape.PointingHandCursor if drill else Qt.CursorShape.ArrowCursor)
            self.chart._show_detail(index)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hovered = -1
        self.chart._show_detail()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._hit(event.position())
            if index >= 0:
                self._selected = index
                self.chart._show_detail(index)
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.update()
                if self.chart._grain != "hour" and self.chart._valid(self.chart._points[index]):
                    self.chart._show_detail()
                    self.chart.periodClicked.emit(self.chart._points[index])
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        indexes = [index for index, _, _ in self._hits]
        key = event.key()
        if indexes and key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End):
            self._hovered = -1
            self.unsetCursor()
            if key == Qt.Key.Key_Home:
                self._selected = indexes[0]
            elif key == Qt.Key.Key_End:
                self._selected = indexes[-1]
            elif self._selected not in indexes:
                self._selected = indexes[-1 if key == Qt.Key.Key_Left else 0]
            else:
                move = -1 if key == Qt.Key.Key_Left else 1
                self._selected = indexes[max(0, min(len(indexes) - 1, indexes.index(self._selected) + move))]
            center = next(point for index, point, _ in self._hits if index == self._selected)
            self.chart.scroll.ensureVisible(round(center.x()), round(center.y()), 65, 30)
            self.chart._show_detail(self._selected)
            self.update()
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self._selected >= 0:
            if self.chart._grain != "hour" and self.chart._valid(self.chart._points[self._selected]):
                self.chart._show_detail()
                self.chart.periodClicked.emit(self.chart._points[self._selected])
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.chart._show_detail()
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        self.chart._show_detail()
        self.update()
        super().focusOutEvent(event)


class _BubbleLegend(QWidget):
    def __init__(self, chart):
        super().__init__(chart)
        self.chart = chart
        self.setFixedHeight(44)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            self.chart._show_detail()
            event.accept()
            return True
        return super().event(event)

    def enterEvent(self, event):
        self.chart._show_detail()
        super().enterEvent(event)

    def paintEvent(self, event):
        c = self.chart
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(_font(12 if T.DARK and self.width() >= 740 else 11))
        width = min(235, self.width() * .32)
        gradient = _scale(0, width)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(0, 11, width, 6), 3, 3)
        p.setPen(QColor(T.C_TEXT2))
        p.drawText(QRectF(0, 20, width * .43, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   c._tr("0 · 低频", "0 · Lower"))
        p.drawText(QRectF(width / 3, 20, width / 3, 18), Qt.AlignmentFlag.AlignCenter,
                   f"{_COLOR_LIMIT / 2:g}")
        p.drawText(QRectF(width * .57, 20, width * .43, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   c._tr(f"{_COLOR_LIMIT}+ · 高频", f"{_COLOR_LIMIT}+ · Higher"))
        title = c._tr("面积＝记录时长", "Area = recorded time")
        labels = []
        for value in c._legend_values:
            hours, minutes = divmod(int(value), 60)
            label = (f"{hours}h" + (f" {minutes}m" if minutes else "")) if hours else f"{minutes}m"
            labels.append((c._radius(value), label, p.fontMetrics().horizontalAdvance(label) + 2))
        xx = self.width() - sum(2*r + 6 + size + 18 for r, _, size in labels) + 18
        p.drawText(QRectF(width+18, 12, xx-width-36, 20),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, title)
        for radius, label, size in labels:
            p.setPen(QPen(QColor(T.C_TEXT3), 1))
            p.setBrush(QColor(T.C_SURFACE))
            p.drawEllipse(QPointF(xx + radius, 22), radius, radius)
            xx += radius * 2 + 6
            p.setPen(QColor(T.C_TEXT2))
            p.drawText(QRectF(xx, 12, size, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
            xx += size + 18
