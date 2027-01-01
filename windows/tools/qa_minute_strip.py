"""Offscreen minute-strip checks with synthetic values and an empty profile."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
profile = tempfile.TemporaryDirectory(prefix="minute-strip-", dir=ROOT)
os.environ["DRYLESS_DATA_DIR"] = profile.name

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QFontDatabase, QHelpEvent, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QToolTip

import config
import theme as T
from widgets.time_bubble_chart import _color, _rate_text
from widgets.trend_chart import TrendChart


def render(chart):
    """Check what Qt actually painted, including scaled labels and legend."""
    text, bars = [], []

    class Recorder(QPainter):
        def drawText(self, rect, flags, label):
            text.append((self.worldTransform().mapRect(rect), label, self.pen().color()))
            super().drawText(rect, flags, label)

        def drawRoundedRect(self, rect, *args):
            if self.brush().gradient() is not None:
                bars.append(rect)
            super().drawRoundedRect(rect, *args)

    with patch("widgets.trend_chart.QPainter", Recorder):
        image = chart.grab().toImage()
    bottom = chart._tiles()[-1].bottom()
    labels = [t for t in text if t[0].center().y() <= bottom]
    footer = [t for t in text if t[0].center().y() > bottom]
    regions = sorted([r for r, _, _ in footer] + bars, key=lambda r: r.x())
    assert all(0 <= r.left() and r.right() <= chart.width() and r.bottom() <= chart.height()
               for r in regions), (chart.width(), regions)
    assert all(a.right() < b.left() for a, b in zip(regions, regions[1:])), regions
    return image, labels, [label for _, label, _ in footer], bars


def check_paint(chart, window, width):
    values = [None, 0, .02, .4, 3.6, 6.3, 12.1, 18.5, 123.4, 20, 25, None]
    chart.setData(values)
    chart.setWindow(window)
    chart.resize(width, 72)
    image, labels, footer, bars = render(chart)
    assert len(labels) == len(values) - 2
    if width >= 600:
        assert len(bars) == 1
        assert 36 <= bars[0].width() <= 170
        assert "0" in footer and any(label.startswith("20+") for label in footer)
    if width >= 808:
        assert bars[0].width() == 170
    dpr = image.devicePixelRatio()
    tiles = chart._tiles()[-len(values):]
    for tile, value, (bounds, label, ink) in zip(tiles[1:-1], values[1:-1], labels):
        assert tile.contains(bounds.center()) and bounds.width() <= tile.width() + .01
        assert (label == "0") == (value == 0)
        assert ink == _rate_text(value)
        # Stay above the glyphs and clear of the rounded corners.
        if width >= 808:
            fill = image.pixelColor(round(tile.center().x() * dpr), round((tile.top() + 1) * dpr))
            assert fill == _color(value), (window, width, value, fill.name(), _color(value).name())
    digits = [label for _, label, _ in labels]
    if tiles[0].width() < 18:
        assert digits[3:7] == ["4", "6", "12", "19"], digits
    if width >= 952 or tiles[0].width() >= 40:
        assert digits[3:7] == ["3.6", "6.3", "12.1", "18.5"], digits
    return digits


def check_controls(chart):
    chart.setWindow(60)
    chart.setData([0, None, 3.6, .001])
    tiles = chart._tiles()
    missing = "无记录" if config.LANGUAGE == "zh" else "No record"
    for index, reading in ((0, missing), (29, missing), (30, missing), (56, "0.0"),
                           (57, missing), (58, "3.6"), (59, "<0.1"), (56, "0.0")):
        point = tiles[index].center().toPoint()
        QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=point)
        assert chart._selected == index
        assert reading in chart.accessibleDescription()
        assert chart.accessibleDescription() in render(chart)[2]
    for key, expected in ((Qt.Key.Key_Right, 57), (Qt.Key.Key_Left, 56), (Qt.Key.Key_Home, 0),
                          (Qt.Key.Key_Up, 0), (Qt.Key.Key_Down, 30), (Qt.Key.Key_Left, 29),
                          (Qt.Key.Key_End, 59), (Qt.Key.Key_Right, 59), (Qt.Key.Key_Escape, -1)):
        QTest.keyClick(chart, key)
        assert chart._selected == expected
    with patch.object(QToolTip, "showText") as popup:
        point = chart.rect().bottomRight()
        QApplication.sendEvent(chart, QHelpEvent(QEvent.Type.ToolTip, point, chart.mapToGlobal(point)))
        assert not popup.called and not QToolTip.isVisible()
    chart.setData([None, float("nan"), -1])
    QTest.keyClick(chart, Qt.Key.Key_End)
    _, labels, footer, bars = render(chart)
    assert not labels and not bars and missing in footer[0]


if __name__ == "__main__":
    app = QApplication([])
    app.setStyle("Fusion")
    for font in (ROOT / "assets" / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))
    chart = TrendChart()
    for mode in ("dark", "light"):
        T.set_appearance(mode, app)
        for config.LANGUAGE in ("zh", "en"):
            for width in (420, 600, 808, 952, 1320):
                for window in (15, 30, 60):
                    digits = check_paint(chart, window, width)
                if width == 808:
                    print(mode, config.LANGUAGE, "60 minutes at 808 px", digits)
                check_controls(chart)
    profile.cleanup()
    print("PASS: minute strip, 60 layouts, keyboard, selection, missing values, tooltip suppression")
