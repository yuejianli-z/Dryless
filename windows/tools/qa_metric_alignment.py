"""Render only MonitorMetrics with synthetic readings and an isolated profile."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from PyQt6.QtGui import QFontDatabase, QFontMetricsF, QPainter
from PyQt6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Capture(QPainter):
    """Keep the actual text bounds, including any horizontal compression."""
    labels = []

    def drawText(self, rect, flags, text):
        transform = self.worldTransform()
        bounds = transform.mapRect(self.boundingRect(rect, flags, text))
        self.labels.append((text, bounds, transform.mapRect(rect), self.font()))
        super().drawText(rect, flags, text)


def check_panel(panel, zh):
    headings = ('持续睁眼', '最近 60 秒') if zh else ('Eyes open', 'Last 60 seconds')
    samples = (
        (None, None, '—', '—'), (0., None, '0.0', '—'), (0., 0., '0.0', '0.0'),
        (1.1, .01, '1.1', '<0.1'), (4.4, .09, '4.4', '<0.1'),
        (9.9, 9.9, '9.9', '9.9'), (10., 10., '10.0', '10.0'),
        (100., 100., '100.0', '100.0'), (86400., 140., '86400.0', '140.0'),
        (12345678., 140., '12345678.0', '140.0'),
    )
    strips = []
    for elapsed, rate, left, right in samples:
        panel.setState(dict(no_blink=elapsed or 0., rolling_rate=rate, face=True),
                       elapsed is not None, True, False)
        Capture.labels.clear()
        image = panel.grab().toImage()
        dpr = image.devicePixelRatio()
        labels = Capture.labels
        titles = [row for row in labels if row[0] in headings]
        numbers = [row for row in labels if row[3].pixelSize() >= 20]
        assert tuple(row[0] for row in titles) == headings
        assert [row[0] for row in numbers] == [left, right]
        if rate is not None:
            assert right + ' /min' in panel.accessibleDescription()
        for pair in (titles, numbers):
            # The same vertical alignment and type size give a shared baseline.
            assert pair[0][2].center().y() == pair[1][2].center().y()
            assert pair[0][3] == pair[1][3]
        assert titles[1][1].bottom() < panel._ring_rect.top()
        for text, bounds, rect, font in labels:
            assert bounds.left() >= rect.left() - .01 and bounds.right() <= rect.right() + .01, text
            assert 0 <= bounds.left() and bounds.right() <= panel.width(), text
        # The smallest ring must clear the top corners of a three-digit rate.
        ring = panel._ring_rect
        center = ring.center()
        _, bounds, _, font = numbers[1]
        metrics = QFontMetricsF(font, panel)
        top = bounds.top() + metrics.ascent() - metrics.capHeight()
        dx = max(center.x() - bounds.left(), bounds.right() - center.x())
        assert dx**2 + (center.y() - top)**2 < (ring.width()/2 - 8)**2
        if elapsed in (9.9, 10.):
            # Compare actual decimal pixels so font fallback cannot hide drift.
            digit = metrics.horizontalAdvance('0')
            points = []
            for title in titles:
                x = title[2].center().x() + digit / 2
                y = numbers[0][2].center().y()
                area = image.copy(round((x-2)*dpr), round((y-2)*dpr), round(4*dpr), round(16*dpr))
                assert len({area.pixel(i, j) for i in range(area.width()) for j in range(area.height())}) > 1
                points.append(area)
            strips.append(points)
    assert strips[0] == strips[1], 'Decimal moved at 9.9 to 10.0'
    return len(samples)


def run():
    import config
    import theme as T
    from widgets.monitor_metrics import MonitorMetrics

    app = QApplication([])
    for font in (ROOT / 'assets' / 'fonts').glob('*.ttf'):
        assert QFontDatabase.addApplicationFont(str(font)) >= 0
    panel = MonitorMetrics()
    count = 0
    with patch('widgets.monitor_metrics.QPainter', Capture):
        for lang in ('zh', 'en'):
            config.LANGUAGE = lang
            for mode in ('dark', 'light'):
                T.set_appearance(mode, app)
                panel.setStyleSheet('background-color: ' + T.C_CARD)
                for size in ((372, 185), (372, 222), (372, 223), (373, 229), (436, 318), (540, 390)):
                    panel.resize(*size)
                    # Default and maximum reminder settings, including the widest tick.
                    for first, interval in ((8, 5), (60, 30)):
                        config.NO_BLINK_ALERT_SEC = first
                        config.ALERT_INTERVAL_SEC = interval
                        count += check_panel(panel, lang == 'zh')
    print(f'Passed {count} isolated metric renders at DPR {panel.devicePixelRatioF():g}')


if __name__ == '__main__':
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    with tempfile.TemporaryDirectory(prefix='dryless-metric-qa-', dir=ROOT) as directory:
        os.environ['DRYLESS_DATA_DIR'] = directory
        run()
