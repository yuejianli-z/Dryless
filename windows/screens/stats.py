"""Saved blink history and the current session's independent minute timeline."""
import math
import os
import sqlite3
import threading
from datetime import date, timedelta

from PyQt6.QtCore import QCoreApplication, QDate, QPointF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QButtonGroup, QComboBox, QDateEdit, QFileDialog, QFrame, QHBoxLayout,
    QDialog, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

import config
import history_store
import theme as T
from stats_data import aggregate_periods, choose_grain
from widgets import Card
from widgets.rhythm_panel import RhythmPanel
from widgets.selection_popup import StyledComboBox, StyledDateEdit
from widgets.soft_icon import SoftIcon
from widgets.time_bubble_chart import TimeBubbleChart, rate_label


def _tr(zh, en):
    return zh if str(getattr(config, "LANGUAGE", "zh")).startswith("zh") else en


def _fnt(size, weight=400):
    font = T.ui_font()
    font.setFamilies([T.FONT_UI] + T.FONT_FB)
    font.setPixelSize(max(12, int(size)))
    font.setWeight({400: QFont.Weight.Normal, 500: QFont.Weight.Medium,
                    600: QFont.Weight.DemiBold, 700: QFont.Weight.Bold}[weight])
    return font


def _label(text="", size=T.TYPE_CAPTION, weight=400, color=None):
    label = QLabel(text)
    label.setFont(_fnt(size, weight))
    label.setStyleSheet(f"color:{color or T.C_TEXT};background:transparent;border:none;")
    return label


def _reserve_width(widget, *translations, padding=0):
    """Language changes replace text inside a slot sized for both translations."""
    width = max(widget.fontMetrics().horizontalAdvance(text) for text in translations) + padding
    widget.setFixedWidth(width)


def _duration(minutes):
    duration, seconds = divmod(round(minutes * 60), 60)
    hours, mins = divmod(duration, 60)
    if not hours and seconds:
        return _tr((f"{mins} 分 " if mins else "") + f"{seconds} 秒",
                   (f"{mins} m " if mins else "") + f"{seconds} s")
    if not hours:
        return _tr(f"{mins} 分钟", f"{mins} min")
    return _tr(f"{hours:,} 小时" + (f" {mins} 分" if mins else ""),
               f"{hours:,} h" + (f" {mins} m" if mins else ""))


class _ComboBox(StyledComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(T.C_TEXT2), 1.4))
        x, y = self.width() - 13, self.height() / 2
        painter.drawLine(QPointF(x - 4, y - 2), QPointF(x, y + 2))
        painter.drawLine(QPointF(x, y + 2), QPointF(x + 4, y - 2))


class _ElidedLabel(QLabel):
    """A single-line status whose full message is available to assistive technology."""
    def setText(self, text):
        self._full_text = text
        self.setAccessibleDescription(text)
        self._update_text()

    def _update_text(self):
        text = getattr(self, "_full_text", "")
        super().setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(0, self.width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_text()


class _MetricNumberRow(QWidget):
    """Align mixed font sizes on their actual text baseline."""
    def __init__(self, labels):
        super().__init__()
        self._labels = labels
        self.setFixedHeight(35)
        for label in labels:
            label.setParent(self)
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            label.show()

    def sizeHint(self):
        visible = [label for label in self._labels if not label.isHidden()]
        return QSize(sum(max(label.minimumWidth(), label.sizeHint().width()) for label in visible) + max(0, len(visible)-1)*4, 35)

    def place(self):
        visible = [label for label in self._labels if not label.isHidden()]
        baseline = self.height() - max((label.fontMetrics().descent() for label in visible), default=0)
        x = 0
        for label in visible:
            metrics = label.fontMetrics()
            width = max(label.minimumWidth(), label.sizeHint().width())
            label.setGeometry(x, baseline-metrics.ascent(), width, metrics.height())
            x += width + 4
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place()


class _Metric(Card):
    """One restrained metric: a label above numbers and smaller baseline units."""
    def __init__(self, icon_name):
        super().__init__(padding=(18, 5, 16, 5))
        self.setFixedHeight(72)
        self.setStyleSheet(
            "QFrame#Card{background:transparent;border:none;}")
        self.setMinimumWidth(145)
        self._title = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._title.setFixedHeight(20)
        self._value = _label("—", 27, 500)
        self._unit = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._secondary_value = _label(size=27, weight=500)
        self._secondary_unit = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        _reserve_width(self._secondary_unit, "分", "m")
        self._number_row = _MetricNumberRow((self._value, self._unit, self._secondary_value, self._secondary_unit))
        self._note = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._note.hide()
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self._icon = SoftIcon(icon_name, size=24, glyph_size=14)
        title_row.addWidget(self._icon)
        title_row.addWidget(self._title, 1)
        self.layout().addLayout(title_row)
        self.layout().addSpacing(3)
        self.layout().addWidget(self._number_row)
        self._number_row.setStyleSheet("background:transparent;border:none;")

    def set_content(self, title, value, note):
        self._title.setText(title)
        self._value.setText(value)
        self._note.setText(note)
        for label in (self._unit, self._secondary_value, self._secondary_unit):
            label.clear()
            label.hide()
        self.setAccessibleDescription(note)
        self.setAccessibleName(f"{title}: {value}. {note}")
        self._number_row.place()

    def set_unit(self, unit, translations=None):
        if translations:
            _reserve_width(self._unit, *translations)
        self._unit.setText(unit)
        self._unit.setVisible(bool(unit))
        self._number_row.place()

    def set_duration(self, minutes):
        duration, seconds = divmod(round(minutes * 60), 60)
        hours, remainder = divmod(duration, 60)
        value, unit = (hours, ("小时", "h")) if hours else (remainder, ("分钟", "min"))
        secondary, secondary_unit = (remainder, ("分", "m")) if hours else (seconds, ("秒", "s"))
        if not value and secondary:
            value, unit, secondary = secondary, secondary_unit, 0
        self._value.setText(f"{value:,}")
        self.set_unit(_tr(*unit), unit)
        if secondary:
            self._secondary_value.setText(str(secondary))
            self._secondary_unit.setText(_tr(*secondary_unit))
            self._secondary_value.show()
            self._secondary_unit.show()
        self.setAccessibleName(f"{self._title.text()}: {_duration(minutes)}. {self._note.text()}")
        self._number_row.place()


class StatsScreen(QWidget):
    _loaded = pyqtSignal(int, object)
    _exported = pyqtSignal(object, object)

    def __init__(self, parent=None, session=None):
        super().__init__(parent)
        self._range = "30"
        self._grain = "auto"
        self._year = date.today().year
        self._start = date.today() - timedelta(days=29)
        self._end = date.today()
        self._synced_date_range = None
        self._days = {}
        self._earliest = None
        self._request = 0
        self._pending = None
        self._import_error = False
        self._write_error = False
        self._maintenance_error = False
        self._loaded.connect(self._apply_summary, Qt.ConnectionType.QueuedConnection)
        self._points = []
        self._history = []
        self._skipped = 0
        self._load_error = False
        self._export_busy = False
        self._export_message = None
        self._export_generation = 0
        self._export_cancelled = threading.Event()
        self._exported.connect(self._apply_export, Qt.ConnectionType.QueuedConnection)
        QCoreApplication.instance().aboutToQuit.connect(self._export_cancelled.set)
        self.destroyed.connect(self._export_cancelled.set)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.page_header = QWidget(self)
        self.page_header.setFixedHeight(36)
        header = QHBoxLayout(self.page_header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        header.addWidget(SoftIcon("chart", size=26, glyph_size=15))
        self._title = _label(size=24, weight=600)
        self._title.setFixedHeight(36)
        header.addWidget(self._title, 1)
        self._export_button = self._button()
        _reserve_width(self._export_button, "导出 CSV", "Export CSV", padding=24)
        self._export_button.clicked.connect(self._export_csv)
        header.addWidget(self._export_button)
        self._range_label = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._range_label.setFixedHeight(20)
        # Share this fixed-height line so a completed export cannot resize the chart.
        range_row = QHBoxLayout()
        range_row.setSpacing(16)
        range_row.addWidget(self._range_label, 0, Qt.AlignmentFlag.AlignLeft)
        self._status = _ElidedLabel()
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setFont(_fnt(12))
        self._status.setStyleSheet(f"color:{T.WARN};background:transparent;border:none;")
        self._status.setFixedHeight(18)
        self._status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        range_row.addWidget(self._status, 1)
        root.addLayout(range_row)

        self._metrics_frame = QFrame()
        self._metrics_frame.setObjectName("StatsMetrics")
        self._metrics_frame.setStyleSheet(
            f"QFrame#StatsMetrics{{background:{T.C_CARD};border:none;border-radius:{T.R_CARD}px;}}")
        metrics = QHBoxLayout(self._metrics_frame)
        metrics.setContentsMargins(0, 0, 0, 0)
        metrics.setSpacing(0)
        self._metrics = [_Metric(name) for name in ("eye", "clock", "calendar", "activity")]
        for index, metric in enumerate(self._metrics):
            if index:
                separator = QFrame()
                separator.setFixedSize(1, 42)
                separator.setStyleSheet(f"background:{T.C_BORDER};border:none;")
                metrics.addWidget(separator, 0, Qt.AlignmentFlag.AlignVCenter)
            metrics.addWidget(metric, 1)
        root.addWidget(self._metrics_frame)

        chart_card = Card(padding=(16, 8, 16, 8))
        chart_card.layout().setSpacing(4)
        chart_card.setObjectName("StatsChart")
        chart_card.setStyleSheet(
            f"QFrame#StatsChart{{background:{T.C_CARD};border:none;border-radius:{T.R_CARD}px;}}")
        controls = QHBoxLayout()
        controls.setSpacing(10)
        self._back_button = self._button()
        _reserve_width(self._back_button, "← 返回", "← Back", padding=24)
        self._back_button.clicked.connect(self._go_back)
        controls.addWidget(self._back_button)
        range_frame = QFrame()
        range_frame.setObjectName("HistoryRange")
        range_frame.setStyleSheet(f"QFrame#HistoryRange{{background:{T.C_SURFACE};border-radius:{T.R_SM}px;}}")
        ranges = QHBoxLayout(range_frame)
        ranges.setContentsMargins(3, 3, 3, 3)
        ranges.setSpacing(2)
        self._range_group = QButtonGroup(self)
        self._range_buttons = {}
        for key in ("30", "year", "all", "custom"):
            button = self._button()
            button.setCheckable(True)
            button.setFixedHeight(30)
            translations = {"30": ("近30天", "30 days"), "year": ("整年", "Year"),
                            "all": ("全部", "All time"), "custom": ("自定义", "Custom")}[key]
            button.setFixedWidth(84)
            button.setStyleSheet(T.segment_style())
            button.clicked.connect(lambda checked=False, value=key: self._range_changed(value))
            self._range_group.addButton(button)
            self._range_buttons[key] = button
            ranges.addWidget(button)
        controls.addWidget(range_frame)
        self._year_combo = self._combo()
        self._year_combo.setFixedWidth(88)
        self._year_combo.currentIndexChanged.connect(self._year_changed)
        controls.addWidget(self._year_combo)
        controls.addStretch(1)
        self._grain_label = _label(color=T.C_TEXT2)
        self._grain_label.setFixedHeight(20)
        _reserve_width(self._grain_label, "气泡粒度", "Group by", padding=2)
        controls.addWidget(self._grain_label)
        self._grain_combo = self._combo()
        self._grain_combo.setFixedWidth(156)
        self._grain_combo.currentIndexChanged.connect(self._grain_changed)
        controls.addWidget(self._grain_combo)
        chart_card.layout().addLayout(controls)

        self._custom = QWidget()
        self._custom.setStyleSheet("background:transparent;border:none;")
        custom = QHBoxLayout(self._custom)
        custom.setContentsMargins(0, 0, 0, 0)
        custom.setSpacing(10)
        self._from_label = _label(color=T.C_TEXT2)
        self._from_label.setFixedHeight(20)
        _reserve_width(self._from_label, "从", "From", padding=2)
        custom.addWidget(self._from_label)
        self._start_edit = self._date_edit()
        self._end_edit = self._date_edit()
        custom.addWidget(self._start_edit)
        self._to_label = _label(color=T.C_TEXT2)
        self._to_label.setFixedHeight(20)
        _reserve_width(self._to_label, "至", "To", padding=2)
        custom.addWidget(self._to_label)
        custom.addWidget(self._end_edit)
        self._apply_button = self._button()
        _reserve_width(self._apply_button, "查看", "Apply", padding=24)
        self._apply_button.clicked.connect(self._apply_dates)
        custom.addWidget(self._apply_button)
        self._date_error = _label(color=T.WARN)
        self._date_error.setFixedHeight(20)
        _reserve_width(self._date_error, "开始日期需早于结束日期", "Start must precede end", padding=2)
        custom.addWidget(self._date_error)
        custom.addStretch(1)
        chart_card.layout().addWidget(self._custom)
        chart_heading = QHBoxLayout()
        chart_heading.setSpacing(10)
        self._chart_title = _label(size=T.TYPE_SECTION, weight=600)
        self._chart_title.setFixedHeight(24)
        chart_heading.addWidget(self._chart_title)
        self._reference_note = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._reference_note.setFixedHeight(20)
        self._reference_note.setAccessibleDescription('NEI: https://www.nei.nih.gov/eye-health-information/healthy-vision/nei-for-kids/visual-system')
        chart_heading.addWidget(self._reference_note, 1)
        self._chart_hint = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._chart_hint.setFixedHeight(20)
        _reserve_width(self._chart_hint, "每小时", "Hourly", "每天", "Daily", "每周", "Weekly", "每月", "Monthly", padding=2)
        self._chart_hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        chart_heading.addWidget(self._chart_hint)
        self._help_button = self._button()
        self._help_button.setFixedSize(26, 26)
        self._help_button.setText("?")
        self._help_button.setStyleSheet(
            f"QPushButton{{color:{T.C_TEXT2};background:transparent;border:1px solid {T.C_BORDER};"
            "border-radius:8px;padding:0;}"
            f"QPushButton:hover{{background:{T.C_BG};color:{T.C_TEXT};}}")
        self._help_button.clicked.connect(self._show_chart_help)
        chart_heading.addWidget(self._help_button)
        chart_card.layout().addLayout(chart_heading)
        self._chart = TimeBubbleChart()
        self._chart.periodClicked.connect(self._drill)
        chart_card.layout().addWidget(self._chart, 1)
        self._empty = QWidget()
        self._empty.setStyleSheet("background:transparent;border:none;")
        empty = QVBoxLayout(self._empty)
        empty.setContentsMargins(20, 12, 20, 12)
        empty.setSpacing(10)
        self._empty.setMinimumHeight(160)
        empty.addStretch(1)
        self._empty_title = _label(size=15, weight=500)
        self._empty_title.setFixedHeight(24)
        self._empty_description = _label(color=T.C_TEXT2)
        self._empty_description.setFixedHeight(40)
        self._empty_description.setWordWrap(True)
        for label in (self._empty_title, self._empty_description):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.addWidget(label)
        empty.addStretch(1)
        chart_card.layout().addWidget(self._empty, 1)
        self._chart_note = _label(color=T.C_TEXT2)
        self._chart_note.setWordWrap(True)
        self._chart_note.hide()
        root.addWidget(chart_card, 1)

        # Stay visible even if saving is off or the selected history range is empty.
        self.rhythm = RhythmPanel(session=session)
        self.rhythm.setFixedHeight(136)
        root.addWidget(self.rhythm)

        self._explanation = _label(size=T.TYPE_CAPTION, color=T.C_TEXT2)
        self._explanation.setWordWrap(True)
        self._explanation.hide()
        # Deliberately avoid opening the store until this page is requested.
        self._render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.rhythm.setFixedHeight(max(136, min(162, self.height() - 470)))

    def _button(self):
        button = QPushButton()
        button.setFont(_fnt(T.TYPE_CONTROL, 400))
        button.setFixedHeight(32)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            f"QPushButton{{background:{T.C_CARD};color:{T.BRAND};border:1px solid transparent;"
            "border-radius:8px;padding:4px 10px;}"
            f"QPushButton:hover{{background:{T.BRAND_SOFT};border-color:transparent;}}"
            f"QPushButton:focus{{border-color:{T.CONTROL_FOCUS};}}"
            f"QPushButton:disabled{{color:{T.C_TEXT3};background:{T.C_BG};}}")
        return button

    def _combo(self):
        combo = _ComboBox()
        combo.setFont(_fnt(T.TYPE_CONTROL))
        combo.setFixedHeight(32)
        combo.setStyleSheet(
            f"QComboBox{{background:{T.C_SURFACE};color:{T.C_TEXT};border:1px solid transparent;"
            "border-radius:8px;padding:4px 9px;}"
            "QComboBox::drop-down{border:none;width:23px;background:transparent;}"
            "QComboBox::down-arrow{image:none;}"
            f"QComboBox:focus{{border-color:{T.CONTROL_FOCUS};}}"
            f"QComboBox QAbstractItemView{{background:{T.C_CARD};color:{T.C_TEXT};"
            f"selection-background-color:{T.C_BG};selection-color:{T.C_TEXT};}}")
        return combo

    def _date_edit(self):
        edit = StyledDateEdit()
        edit.setCalendarPopup(True)
        edit.setDisplayFormat("yyyy/MM/dd")
        edit.setFont(_fnt(T.TYPE_CONTROL))
        edit.setFixedWidth(132)
        edit.setFixedHeight(32)
        edit.setDateRange(QDate(1900, 1, 1), QDate.currentDate())
        edit.setStyleSheet(f"QDateEdit{{background:{T.C_CARD};border:1px solid {T.C_BORDER};"
                          "border-radius:8px;padding:4px 7px;}"
                          "QDateEdit::drop-down{border:none;width:22px;background:transparent;}")
        return edit

    def _resolve_range(self):
        today = date.today()
        if self._range == "30":
            self._start, self._end = today - timedelta(days=29), today
        elif self._range == "year":
            self._start = date(self._year, 1, 1)
            self._end = min(date(self._year, 12, 31), today)
        elif self._range == "all":
            self._start = self._earliest if self._earliest and self._earliest <= today else today - timedelta(days=29)
            self._end = today

    def _snapshot(self):
        return self._range, self._grain, self._year, self._start, self._end

    def _range_changed(self, key):
        self._range, self._grain = key, "auto"
        self._history.clear()
        self._export_message = None
        self._refresh()

    def _year_changed(self, index):
        year = self._year_combo.itemData(index)
        if year is not None:
            self._year = int(year)
            self._history.clear()
            self._refresh()

    def _grain_changed(self, index):
        grain = self._grain_combo.itemData(index)
        if grain is not None:
            self._grain = grain
            self._render()

    def _apply_dates(self):
        start, end = self._start_edit.date().toPyDate(), self._end_edit.date().toPyDate()
        if start > end:
            self._date_error.setText(_tr("开始日期需早于结束日期", "Start must precede end"))
            return
        self._start, self._end, self._grain = start, end, "auto"
        self._date_error.clear()
        self._history.clear()
        self._export_message = None
        self._refresh()

    def _drill(self, point):
        if self._effective_grain == "hour":
            return
        self._history.append(self._snapshot())
        self._range, self._grain = "custom", "auto"
        self._start = point["start"].date()
        self._end = (point["end"] - timedelta(microseconds=1)).date()
        self._refresh()

    def _go_back(self):
        if self._history:
            self._range, self._grain, self._year, self._start, self._end = self._history.pop()
            self._refresh()

    def history_changed(self):
        """Forget cached totals and invalidate queued UI callbacks before reloading."""
        self._export_generation += 1
        self._export_message = None
        self._export_busy = False
        self._history.clear()
        self._days = {}
        self._earliest = None
        self._skipped = 0
        self._load_error = self._write_error = self._import_error = False
        self._range, self._grain = "30", "auto"
        self._year = date.today().year
        self._resolve_range()
        self._render()
        self._refresh()

    def _refresh(self):
        self._resolve_range()
        self._sync_controls()
        self._request += 1
        token = self._request
        if self._pending is not None:
            self._pending.cancel()
        self._export_button.setEnabled(False)
        self._pending = history_store.summary_async(self._start, self._end, self._range == "all")

        def finished(future):
            if not future.cancelled():
                try:
                    self._loaded.emit(token, future)
                except RuntimeError:
                    pass  # The page was closed while the query ran.

        self._pending.add_done_callback(finished)

    def _apply_summary(self, token, future):
        if token != self._request:
            return
        self._pending = None
        try:
            self._days, self._earliest, self._skipped, self._import_error = future.result()
            self._load_error = False
        except (OSError, ValueError, TypeError, OverflowError, sqlite3.Error):
            self._days, self._skipped, self._load_error = {}, 0, True
        self._resolve_range()
        self._render()

    def _sync_controls(self):
        for key, button in self._range_buttons.items():
            button.setChecked(key == self._range)
            button.setText({"30": _tr("近30天", "30 days"), "year": _tr("整年", "Year"),
                            "all": _tr("全部", "All time"), "custom": _tr("自定义", "Custom")}[key])
        today = date.today()
        earliest = min((self._earliest or today).year, today.year)
        self._year_combo.blockSignals(True)
        self._year_combo.clear()
        for year in range(today.year, max(1899, earliest - 1), -1):
            self._year_combo.addItem(str(year), year)
        self._year_combo.setCurrentIndex(self._year_combo.findData(self._year))
        self._year_combo.blockSignals(False)
        self._year_combo.setVisible(self._range == "year")
        self._year_combo.setAccessibleName(_tr("选择年份", "Choose year"))
        self._grain_label.setText(_tr("气泡粒度", "Group by"))
        self._grain_combo.blockSignals(True)
        self._grain_combo.clear()
        names = {"hour": _tr("小时", "Hour"), "day": _tr("日", "Day"),
                 "week": _tr("周", "Week"), "month": _tr("月", "Month")}
        auto = names[choose_grain(self._start, self._end)]
        self._grain_combo.addItem(_tr(f"自动 · 按{auto}", f"Auto · {auto}"), "auto")
        for key in ("day", "week", "month"):
            self._grain_combo.addItem(_tr(f"按{names[key]}", names[key]), key)
        self._grain_combo.setCurrentIndex(self._grain_combo.findData(self._grain))
        self._grain_combo.blockSignals(False)
        self._grain_combo.setAccessibleName(_tr("每个气泡代表的时间", "Time represented by each bubble"))
        self._custom.setVisible(self._range == "custom")
        date_range = (self._range, self._start, self._end)
        if date_range != self._synced_date_range:
            self._start_edit.setDate(QDate(self._start.year, self._start.month, self._start.day))
            self._end_edit.setDate(QDate(self._end.year, self._end.month, self._end.day))
            self._synced_date_range = date_range
            self._date_error.clear()
        self._from_label.setText(_tr("从", "From"))
        if self._date_error.text():
            self._date_error.setText(_tr("开始日期需早于结束日期", "Start must precede end"))
        self._to_label.setText(_tr("至", "To"))
        self._apply_button.setText(_tr("查看", "Apply"))
        self._back_button.setVisible(bool(self._history))
        self._back_button.setText(_tr("← 返回", "← Back"))

    def report_maintenance(self, failed):
        if self._maintenance_error != failed:
            self._maintenance_error = failed
            self._render()

    def report_write_error(self):
        # A later successful read does not recover a lost minute.
        if not self._write_error:
            self._write_error = True
            self._render()

    def _render(self):
        self._sync_controls()
        selected = {d: rows for d, rows in self._days.items() if self._start <= d <= self._end}
        minutes = sum(r["minutes"] for rows in selected.values() for r in rows)
        total = sum(r["blinks"] or 0 for rows in selected.values() for r in rows)
        recorded_days = sum(any(r["minutes"] for r in rows) for rows in selected.values())
        mean = total / minutes if minutes else None
        self._effective_grain = choose_grain(self._start, self._end) if self._grain == "auto" else self._grain
        self._points, unplaced = aggregate_periods(self._days, self._start, self._end, self._effective_grain)
        self._title.setText(_tr("统计", "Statistics"))
        self._range_label.setText(f"{self._start:%Y/%m/%d} — {self._end:%Y/%m/%d}")
        day_count = (self._end - self._start).days + 1
        day_unit = "day" if day_count == 1 else "days"
        contents = [
            (_tr("总眨眼", "Total blinks"), f"{total:,}" if minutes else "—", _tr("当前日期范围", "In this date range")),
            (_tr("记录时长", "Recorded time"), _duration(minutes), _tr("按有效检测时长计算", "Based on tracked time")),
            (_tr("记录天数", "Recorded days"), str(recorded_days), _tr(f"范围共 {day_count:,} 天", f"Of {day_count:,} calendar {day_unit}")),
            (_tr("记录平均频率", "Recorded average"), rate_label(mean) if mean is not None else "—", _tr("次 / 记录分钟", "Blinks / saved minute")),
        ]
        for metric, content in zip(self._metrics, contents):
            metric.set_content(content[0], "—" if self._load_error else content[1], content[2])
        if not self._load_error:
            self._metrics[1].set_duration(minutes)
            units = (f"/ {day_count:,} 天", f"/ {day_count:,} {day_unit}")
            self._metrics[2].set_unit(_tr(*units), units)
            self._metrics[3].set_unit(_tr("次/分", "/min"), ("次/分", "/min"))
        self._chart_title.setText(_tr("眨眼频率与记录时长", "Blink rate and recorded time"))
        names = {"hour": _tr("每小时", "Hourly"), "day": _tr("每天", "Daily"),
                 "week": _tr("每周", "Weekly"), "month": _tr("每月", "Monthly")}
        self._chart_hint.setText(names[self._effective_grain])
        day_rates = [sum(r["blinks"] or 0 for r in rows) / seconds for rows in selected.values()
                     if (seconds := sum(r["minutes"] for r in rows))]
        axis_max = max(30, math.ceil(max(day_rates, default=0) / 10) * 10)
        point_mean = sum(p["total"] or 0 for p in self._points) / sum(p["minutes"] for p in self._points) if any(p["minutes"] for p in self._points) else None
        self._chart.set_data(self._points, self._effective_grain, point_mean, axis_max=axis_max)
        self._chart.set_language()
        self._help_button.setAccessibleName(_tr("图表说明", "About this chart"))
        self._help_button.setAccessibleDescription(_tr("查看计算方式、颜色与参考范围", "Frequency, colors and reference range"))
        self._reference_note.setText(_tr("浅绿带为参考范围 15–20 次/分 · 虚线为均值 · 空心点为缺失",
                                         "Green band 15–20/min · Dashed line for mean · Hollow dots for gaps"))
        self._metrics[3].setAccessibleDescription(_tr(f'总眨眼 {total:,} ÷ 记录分钟 {minutes:,.2f}', f'{total:,} blinks ÷ {minutes:,.2f} recorded minutes'))
        has_points = any(p["minutes"] for p in self._points)
        # Hide the previous view first. If both briefly participate in the
        # layout, Qt expands a small window to fit both minimum heights.
        show_chart = has_points and not self._load_error
        current, other = (self._chart, self._empty) if show_chart else (self._empty, self._chart)
        other.hide()
        current.show()
        self._empty_title.setText(_tr("这段时间还没有记录", "No records in this period"))
        self._empty_description.setText(_tr("试试其他日期范围，或使用 Dryless 开始积累记录。", "Try another date range, or use Dryless to start recording."))
        if not config.SAVE_HISTORY:
            self._empty_description.setText(_tr(
                "当前只显示实时统计。你可以在设置中开启“保存眨眼历史”。",
                "Only live statistics are updated. You can turn on Save blink history in Settings."))
        if self._load_error:
            self._empty_title.setText(_tr("暂时无法读取记录", "History could not be read"))
            self._empty_description.setText(_tr("历史文件暂时无法读取或解析，原文件未修改。", "The history file could not be read or parsed. It was not changed."))
        elif selected and not minutes:
            self._empty_title.setText(_tr("有效检测时间不足", "Insufficient tracking time"))
            self._empty_description.setText(_tr("每分钟至少检测到眼睛 30 秒才计入统计。", "At least 30 tracked seconds per minute are needed."))
        elif minutes and not has_points:
            self._empty_title.setText(_tr("这些记录缺少小时信息", "These records have no hourly timestamps"))
            self._empty_description.setText(_tr("切换到按日、周或月，可以查看已有记录。", "Switch to day, week or month to view these records."))
        self._chart_note.setText(_tr(
            "数值显示在图内下方 · 点击气泡展开 · 空白表示无记录，0 次记录保留 · 虚线轮廓表示部分周期",
            "Values appear below the chart · Click to explore · Gaps mean no records; recorded zeroes remain · Dashed outline: partial period"))
        self._chart_note.hide()
        self._explanation.setText(_tr(
            "频率 = 总眨眼 ÷ 有效记录分钟。面积表示累计记录时长。",
            "Frequency = total blinks ÷ tracked minutes. Area shows recorded time."))
        messages = []
        if self._maintenance_error:
            messages.append(_tr("本机历史可能未完整清理，请检查文件权限。",
                                "History cleanup incomplete. Check file permissions."))
        if not config.SAVE_HISTORY:
            messages.append(_tr("已关闭历史保存，仍可查看已有记录和实时眨眼节律。",
                                "Saving is off. Past records and live blink rhythm remain available."))
        if self._write_error:
            messages.append(_tr("部分记录未能保存，请检查可用空间或文件权限。",
                                "Some records could not be saved. Check disk space or file permissions."))
        if self._import_error:
            messages.append(_tr("旧记录导入失败，原文件已保留。", "Legacy import failed. The original file was preserved."))
        if self._skipped:
            messages.append(_tr(f"已跳过 {self._skipped} 条格式异常的记录", f"Skipped {self._skipped} invalid records"))
        if unplaced:
            messages.append(_tr(f"{unplaced} 条记录缺少有效时间，仅小时图未计入；日/周/月及导出均保留", f"{unplaced} records lack valid times: excluded only from hourly points, retained in daily/weekly/monthly views and export"))
        self._history_messages = messages
        self._sync_export()

    def _sync_export(self):
        # Export completion must not reset the user's active chart or filters.
        busy = self._export_busy
        self._export_button.setText(_tr("导出中…", "Exporting…") if busy else _tr("导出 CSV", "Export CSV"))
        self._export_button.setEnabled(
            not busy and self._pending is None and not self._load_error
            and any(self._start <= day <= self._end for day in self._days))
        self._export_button.setAccessibleDescription(
            _tr("正在导出分钟记录", "Exporting minute records") if busy else
            _tr("导出当前日期范围内已保存的逐分钟记录", "Export saved minute records in this date range"))
        messages = list(self._history_messages)
        if self._export_message:
            messages.insert(1 if self._write_error else 0, _tr(*self._export_message))
        self._status.setText(" · ".join(messages))
        self._status.setVisible(bool(messages))

    def _show_chart_help(self):
        message = _tr(
            "频率 = 总眨眼次数 × 60 ÷ 有效检测秒数。有效检测不足 30 秒的分钟不计入统计。\n\n"
            "气泡面积表示记录时长；红 → 黄 → 绿表示频率从低到高，不代表越高越健康。\n\n"
            "浅绿带固定为一般参考 15–20 次/分；灰色虚线随当前记录平均值变化。一般参考不代表个人健康范围。\n\n"
            "空心点表示缺失，真实 0 次记录保留。没有有效秒数的旧记录沿用原来的分钟口径。\n\n"
            "数值显示在图内下方，点击气泡展开更短周期；虚线轮廓表示仅覆盖部分周期。\n\n"
            "一般参考来源：NEI · Visual System",
            "Frequency = total blinks × 60 ÷ tracked seconds. Minutes with less than 30 tracked seconds are excluded.\n\n"
            "Bubble area represents recorded time. Red → yellow → green shows lower to higher frequency, not a health score.\n\n"
            "The pale green band is a fixed general reference of 15–20/min. The dashed line follows the recorded average. The reference is not a personal health assessment.\n\n"
            "Hollow dots show gaps. Measured zeroes are included. Older records without tracked seconds retain the original saved-minute unit.\n\n"
            "Values appear below the chart; click a bubble to explore. Dashed outlines mark partial periods.\n\n"
            "General reference: NEI · Visual System")
        # Keep the dismiss button reachable even on a heavily scaled display.
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        title = _tr("图表说明", "About this chart")
        dialog.setWindowTitle("Dryless")
        dialog.setAccessibleName(title)
        # Inherit the app icon so camera toggles also update the title bar.
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 14, 20, 16)
        layout.setSpacing(12)
        heading = QHBoxLayout()
        heading.addWidget(SoftIcon("brand_eye", size=32, glyph_size=32, tile=False))
        heading.addWidget(_label(title, 17, 600), 1)
        layout.addLayout(heading)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        body = _label(message, 13)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(body)
        scroll.viewport().setAutoFillBackground(False)
        body.setAutoFillBackground(False)
        layout.addWidget(scroll, 1)
        close = QPushButton(_tr("知道了", "OK"))
        close.setDefault(True)
        close.setFixedSize(84, 32)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(
            f"QPushButton{{background:{T.BRAND_SOFT};color:{T.BRAND};border:none;border-radius:8px;}}"
            f"QPushButton:hover{{color:{T.BRAND_HOVER};}}")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        bounds = self.screen().availableGeometry()
        width = min(520, bounds.width() - 48)
        height = body.heightForWidth(width - 40) + 126
        dialog.resize(width, min(height, bounds.height() - 72))
        dialog.open()

    def _export_csv(self):
        cancelled = self._export_cancelled
        if self._export_busy or cancelled.is_set() or not self._export_button.isEnabled():
            return
        # The native dialog can run a nested event loop, including chart refreshes.
        start, end = self._start, self._end
        generation = self._export_generation
        self._export_busy = True
        self._export_button.setEnabled(False)
        try:
            target, _ = QFileDialog.getSaveFileName(
                self, _tr("导出分钟记录", "Export minute records"), f"dryless-minutes-{start}-{end}.csv",
                _tr("CSV 文件 (*.csv)", "CSV files (*.csv)"))
            if cancelled.is_set() or generation != self._export_generation:
                return
            if not target:
                self._export_busy = False
                self._sync_export()
                return
            if not target.lower().endswith(".csv"):
                target += ".csv"
            job = history_store.export_csv_async(start, end, target, cancelled)
        except Exception as error:
            self._export_failed(error)
            return
        self._export_message = None
        self._sync_export()

        def finished(future):
            if not cancelled.is_set():
                try:
                    self._exported.emit(future, (generation, start, end, os.path.basename(target)))
                except RuntimeError:
                    pass  # The page was deleted after the job finished.

        job.add_done_callback(finished)

    def _apply_export(self, future, details):
        generation, start, end, filename = details
        if self._export_cancelled.is_set() or generation != self._export_generation:
            return
        try:
            count = future.result()
        except Exception as error:
            self._export_failed(error)
            return
        suffix = f" · {start} — {end} · {filename}"
        self._export_busy = False
        self._export_message = (f"已导出 {count:,} 条分钟记录" + suffix,
                                f"Exported {count:,} minute records" + suffix)
        self._sync_export()

    def _export_failed(self, error):
        self._export_busy = False
        if isinstance(error, sqlite3.Error):
            self._export_message = ("导出失败，无法读取历史记录，请稍后重试。",
                                    "Export failed. Could not read history. Try again later.")
        else:
            self._export_message = ("导出失败，请关闭占用文件的程序，或检查可用空间和写入权限。",
                                    "Export failed. Close the file or check disk space and write permissions.")
        self._sync_export()

    def update_stats(self):
        self._refresh()

    def retranslate(self):
        self.rhythm.retranslate()
        self._render()
