"""Offscreen checks of the single-row minute strip with synthetic data only."""
import math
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

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QColor, QFontDatabase, QFontMetricsF, QHelpEvent, QMouseEvent, QPainter, QPalette
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QToolTip

import config
import theme as T
from widgets.time_bubble_chart import _color
from widgets.trend_chart import TrendChart


def render(chart):
    """Read actual Qt output, including transformed text and the gradient."""
    text, gradients = [], []

    class Recorder(QPainter):
        def drawText(self, rect, flags, label):
            bounds = self.worldTransform().mapRect(rect)
            text.append((bounds, label, self.pen().color(), QFontMetricsF(self.font(), chart)))
            super().drawText(rect, flags, label)

        def drawRoundedRect(self, rect, *args):
            if self.brush().gradient() is not None:
                gradients.append(rect)
            super().drawRoundedRect(rect, *args)

    with patch("widgets.trend_chart.QPainter", Recorder):
        image = chart.grab().toImage()
    bottom = chart._tiles()[-1].bottom()
    labels = [t for t in text if t[0].center().y() <= bottom]
    footer = [t for t in text if t[0].center().y() > bottom]
    regions = sorted([t[0] for t in footer] + gradients, key=lambda r: r.x())
    assert all(0 <= r.left() and r.right() <= chart.width() and r.bottom() <= chart.height()
               for r in regions), (chart.width(), regions)
    assert all(a.right() < b.left() for a, b in zip(regions, regions[1:])), regions
    return image, labels, [t[1] for t in footer], gradients


def pixel(image, x, y):
    dpr = image.devicePixelRatio()
    return image.pixelColor(int(x * dpr), int(y * dpr))


def luminance(color):
    channels = color.redF(), color.greenF(), color.blueF()
    return sum(k * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
               for k, v in zip((.2126, .7152, .0722), channels))


def check_paint(chart, window, width, height):
    # The first seven match the macOS colour regression. In narrow cells 6.3
    # and 6.2 read alike but must retain distinct cap colours and heights.
    values = [12.1, 6.3, 6.2, 5.1, 7.4, 11.4, 3.6, None, 0, .02, .4, 12.5, 30, 20, 15]
    chart.setData(values)
    chart.setWindow(window)
    chart.resize(width, height)
    image, labels, footer, gradients = render(chart)
    assert len(labels) == len(values) - 1
    if width >= 600:
        assert len(gradients) == 1 and 36 <= gradients[0].width() <= 170
        assert "0" in footer and any(label.startswith("20+") for label in footer)
    if width >= 808:
        assert gradients[0].width() == 170

    tiles = chart._tiles()
    assert len(tiles) == window and len({tile.y() for tile in tiles}) == 1
    assert all(math.isclose(tile.center().x(), (i + .5) * width / window)
               for i, tile in enumerate(tiles))
    caps = chart._caps()[-len(values):]
    assert caps[7] is None and all(c is not None for i, c in enumerate(caps) if i != 7)
    bottom = caps[8].center().y()
    top = caps[12].center().y()
    assert top < bottom and caps[1].top() < caps[2].top()
    assert len({bounds.center().y() for bounds, *_ in labels}) == 1
    digits = iter(labels)
    colors = []
    dpr = image.devicePixelRatio()
    card = QColor(T.C_CARD)
    text_row = labels[0][0]
    for tile, cap, value in zip(tiles[-len(values):], caps, values):
        x = tile.center().x()
        # Count actual glyph pixels in this column, away from neighbouring ink.
        # A clipped drawText call alone would still appear in the recorder.
        painted = any(image.pixel(px, py) != card.rgb()
                      for py in range(math.ceil(text_row.top() * dpr), int(text_row.bottom() * dpr))
                      for px in range(math.ceil((tile.left() + 1) * dpr), int((tile.right() - 1) * dpr)))
        assert painted == (value is not None), (width, window, value)
        if value is None:
            # The missing marker is hollow. Its rim must still be visible.
            assert pixel(image, x, bottom) == card
            assert max(abs(luminance(pixel(image, x, bottom - offset)) - luminance(card))
                       for offset in (2, 2.5, 3, 3.5, 4)) > .04
            continue
        assert math.isclose(x, cap.center().x()) and cap.height() == 4
        assert math.isclose(cap.center().y(), bottom - (bottom - top) * value / 30, abs_tol=1e-8)
        fill = pixel(image, x, cap.center().y())
        assert fill == _color(value), (window, width, value, fill.name(), _color(value).name())
        colors.append(fill.name())

        bounds, label, ink, metrics = next(digits)
        assert bounds.top() > bottom + 2 and bounds.bottom() <= chart.height() - 18
        assert math.isclose(x, bounds.center().x()) and bounds.width() <= tile.width() + .01
        # Text sits on the card, not on the cap. Check the selected ink too.
        fg, bg = sorted((luminance(ink), luminance(QColor(T.C_CARD))))
        assert (bg + .05) / (fg + .05) >= 4.5, (ink.name(), T.C_CARD)
        assert (label == "0") == (value == 0)
        if value >= .5:
            detail = f"{value:.1f}".removesuffix(".0")
            wide = tile.width() >= 18 and metrics.horizontalAdvance(detail) <= tile.width() - 2.5
            assert label == (detail if wide else str(math.floor(value + .5))), (width, window, value, label)
    assert len(set(colors[:7])) == 7
    # A real shaft, sampled away from both the cap and the horizontal guides.
    x = caps[12].center().x()
    y = (top + bottom) / 2
    shaft = pixel(image, x, y)
    assert max(shaft.getRgb()[:3]) - min(shaft.getRgb()[:3]) < 15
    adjacent = pixel(image, x + tiles[0].width() * .45, y)
    assert abs(luminance(shaft) - luminance(adjacent)) > .025, (
        width, window, T.DARK, shaft.name(), adjacent.name())
    return [t[1] for t in labels]


def check_windows(chart):
    chart.resize(750, 78)
    chart.setWindow()
    for count, expected in ((0, 15), (15, 15), (16, 30), (30, 30), (31, 60), (60, 60), (61, 60)):
        chart.setData([None] * count)
        assert chart.windowMinutes() == expected and chart._ceiling() == 30
    # The largest value outside the most recent 60 must never affect the plot.
    chart.setData([190, 140] + [None] * 57 + [0, 13.75])
    assert chart._ceiling() == 140 and len(chart._data) == 60
    baseline = chart._caps()[-2].center().y()
    top = chart._caps()[0].center().y()
    for window in (15, 30, 60):
        chart.setWindow(window)
        assert chart._ceiling() == 140
        assert math.isclose((baseline - chart._caps()[-1].center().y()) / (baseline - top), 13.75 / 140)
        for width in (490, 750, 808, 952, 1350):
            chart.resize(width, 78)
            assert chart._hit(QPointF(0, 10)) == 0
            assert chart._hit(QPointF(math.nextafter(width, 0), 10)) == window - 1
            assert chart._hit(QPointF(4, chart.height() - 1)) == -1
            for i in range(1, window):
                edge = width / window * i
                assert chart._hit(QPointF(edge, 10)) == i
                assert chart._hit(QPointF(math.nextafter(edge, 0), 10)) == i - 1
    chart.setData([0, 15, 30])
    assert chart._ceiling() == 30
    assert math.isclose(chart._caps()[-2].center().y(), (baseline + top) / 2)


def check_dense_labels(chart):
    """Cover all tenths, including floor labels and the 20+ colour limit."""
    chart.resize(750, 78)
    chart.setWindow(60)
    for start in (0, 60, 120, 180):
        values = [i / 10 for i in range(start, start + 60)]
        chart.setData(values)
        image, labels, _, _ = render(chart)
        assert len(labels) == 60
        for cap, value, (_, text, ink, _) in zip(chart._caps(), values, labels):
            assert text == ("<1" if 0 < value < .5 else str(math.floor(value + .5)))
            assert pixel(image, cap.center().x(), cap.center().y()) == _color(value)
            fg, bg = sorted((luminance(ink), luminance(QColor(T.C_CARD))))
            assert (bg + .05) / (fg + .05) >= 4.5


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
                          (Qt.Key.Key_Left, 0), (Qt.Key.Key_End, 59), (Qt.Key.Key_Right, 59),
                          (Qt.Key.Key_Escape, -1), (Qt.Key.Key_Left, 58)):
        QTest.keyClick(chart, key)
        assert chart._selected == expected

    def move(slot, buttons=Qt.MouseButton.NoButton):
        point = tiles[slot].center()
        QApplication.sendEvent(chart, QMouseEvent(QEvent.Type.MouseMove, point, point,
                              Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier))

    with patch.object(QToolTip, "showText") as popup:
        move(57)
        assert chart._selected == 58 and chart._active() == 57
        assert missing in chart.accessibleDescription() and chart.accessibleDescription() in render(chart)[2]
        point = chart.rect().bottomRight()
        QApplication.sendEvent(chart, QHelpEvent(QEvent.Type.ToolTip, point, chart.mapToGlobal(point)))
        assert not popup.called and not QToolTip.isVisible()
        QApplication.sendEvent(chart, QEvent(QEvent.Type.Leave))
        assert chart._active() == 58 and "3.6" in chart.accessibleDescription()
        move(29, Qt.MouseButton.LeftButton)
        move(30, Qt.MouseButton.LeftButton)
        assert chart._selected == chart._active() == 30
    chart.setData([None, float("nan"), float("inf"), -1])
    assert chart._hovered == chart._selected == -1
    _, labels, footer, gradients = render(chart)
    assert not labels and not gradients and missing in footer[0]

    chart.setData([0, None, 2, 600/49], samples=[(0, 60), None, (1, 30), (10, 49)],
                  times=["23:58", "23:59", "00:00", "00:01"])
    legend = render(chart)[3]
    assert len(legend) == 1
    for slot, stamp, reading in ((59, "00:01", "12.2"), (58, "00:00", "2.0"),
                                  (57, "23:59", missing), (56, "23:58", "0.0")):
        move(slot)
        detail = chart.accessibleDescription()
        _, _, footer, gradients = render(chart)
        assert detail.startswith(stamp) and reading in detail and detail in footer
        assert gradients == legend, (detail, gradients, legend)
        if slot == 58:
            assert ("1 次 · 30 秒有效" if config.LANGUAGE == "zh" else "1 blink · 30 s valid") in detail
    chart.setWindow(15)
    assert chart._selected == chart._hovered == -1 and chart._active() == 14
    assert "00:01" in chart.accessibleDescription()


if __name__ == "__main__":
    app = QApplication([])
    app.setStyle("Fusion")
    for font in (ROOT / "assets" / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(font))
    chart = TrendChart()
    check_windows(chart)
    sizes = ((420, 78), (600, 78), (750, 78), (808, 96), (952, 112),
             (1080, 112), (1320, 128), (1350, 128))
    for mode in ("dark", "light"):
        T.set_appearance(mode, app)
        # A standalone widget has no card parent. Supply its actual backdrop.
        palette = chart.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(T.C_CARD))
        chart.setPalette(palette)
        chart.setAutoFillBackground(True)
        check_dense_labels(chart)
        for config.LANGUAGE in ("zh", "en"):
            for width, height in sizes:
                for window in (15, 30, 60):
                    digits = check_paint(chart, window, width, height)
                if width == 750:
                    assert digits[:7] == ["12", "6", "6", "5", "7", "11", "4"]
                if width >= 750:
                    check_controls(chart)
    profile.cleanup()
    print("PASS: 96 single-row layouts, shared scale, cap colours, label contrast and controls")
