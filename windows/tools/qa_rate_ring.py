"""Offscreen tests of the monitor ring, without a camera or personal history."""
import math
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
profile = tempfile.TemporaryDirectory(prefix="dryless-ring-")
os.environ["DRYLESS_DATA_DIR"] = profile.name

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication
from live_metrics import ObservedBlinkWindows
import theme as T
from widgets.monitor_metrics import MonitorMetrics
from widgets.time_bubble_chart import _color


def ring_pixel(widget, fraction):
    image = widget.grab().toImage()
    rect = widget._ring_rect.adjusted(5, 5, -5, -5)
    radians = math.radians(225 - 270 * fraction)
    x = rect.center().x() + rect.width() * math.cos(radians) / 2
    y = rect.center().y() - rect.height() * math.sin(radians) / 2
    ratio = image.devicePixelRatio()
    return image.pixelColor(round(x * ratio), round(y * ratio))


def check_ring(widget):
    rail = QColor(T.C_BORDER if T.DARK else T.C_SURFACE)
    with patch("widgets.monitor_metrics.monotonic") as now:
        def sample(t, rate, state="open"):
            now.return_value = t
            widget.setState(dict(sample_time=t, rolling_rate=rate, eye_state=state,
                                 face=True), True, True, False)

        sample(0., None)
        assert ring_pixel(widget, 0) == rail and widget._display_rate is None
        sample(1., 0.)
        assert ring_pixel(widget, 0) == _color(0) and widget._display_rate == 0
        assert ring_pixel(widget, .05) == rail
        sample(1.49, 11.04)
        assert ring_pixel(widget, 0) == _color(0)
        sample(1.5, 11.04)
        assert widget._display_rate == 11 and 0 < widget._arc_value(1.6) < 11
        now.return_value = 1.75
        assert _color(11.04) != _color(11)
        assert ring_pixel(widget, .1) == _color(11.04)
        sample(2., 10.96)
        assert widget._display_rate == 11 and ring_pixel(widget, .1) == _color(10.96)
        for t, rate in ((3., 20.), (4., 30.), (5., 49.), (6., 0.)):
            sample(t, rate)
            now.return_value = t + .25
            assert widget._display_rate == rate and widget._arc_value(t + .25) == min(40, rate)
            for part in (0, .45, .65, .85):
                assert ring_pixel(widget, part) == (_color(rate) if rate >= part * 40 else rail)
        sample(6.3, None)
        assert ring_pixel(widget, 0) == rail and not widget._ring_clock.isActive()

        # Closed eyes don't invalidate earlier samples. The rolling rate
        # expires only when less than 30 s of valid tracking remains.
        window = ObservedBlinkWindows(0)
        for frame in range(601):
            result = window.sample(frame / 10, "open", frame > 0 and frame % 50 == 0)
        assert result["rate"] == 12
        for t, state in ((60., "open"), (60.1, "closed"), (63., "resting"), (90., "resting")):
            if t > 60:
                result = window.sample(t, state, False)
            sample(t, result["rate"], state)
            assert result["rate"] is not None and widget._display_rate == round(result["rate"], 1)
            assert ring_pixel(widget, .1) == _color(result["rate"])
        sample(90.1, window.sample(90.1, "resting", False)["rate"], "resting")
        assert widget._display_rate is None and ring_pixel(widget, 0) == rail


if __name__ == "__main__":
    app = QApplication([])
    metrics = MonitorMetrics()
    metrics.resize(436, 318)
    metrics.show()
    try:
        for mode in ("light", "dark"):
            T.set_appearance(mode, app)
            app.processEvents()
            check_ring(metrics)
            print(f"Rate ring passed: {mode}, DPR {metrics.devicePixelRatioF():g}")
    finally:
        metrics.close()
        profile.cleanup()
