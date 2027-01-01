"""Desktop rendering/interaction checks with synthetic data, never live camera data."""
import math, os, sys, json, tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
profile = tempfile.TemporaryDirectory(prefix='dryless-live-qa-', dir=ROOT)
os.environ['DRYLESS_DATA_DIR'] = profile.name
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import ui, config
from main import GLOBAL_QSS
from PyQt6.QtWidgets import QApplication, QToolTip
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, Qt
from PyQt6.QtGui import QFontMetricsF, QHelpEvent, QImage, QPainter
from PyQt6.QtTest import QSignalSpy, QTest
from microbreak import PRESENCE_SECONDS
from widgets.time_bubble_chart import TimeBubbleChart, _color, _scale
from widgets.trend_chart import TrendChart

app=QApplication([]);app.setStyle('Fusion');ui.load_bundled_fonts();app.setStyleSheet(GLOBAL_QSS)
checks=[]
def check(name, value):
    checks.append({'name':name, 'pass':bool(value)})

def check_minute_tiles():
    chart = TrendChart()
    chart.resize(750, 78)
    painted = []

    class TilePainter(QPainter):
        def drawText(self, rect, flags, label):
            painted.append((self.worldTransform().map(rect.center()), label))
            super().drawText(rect, flags, label)

    # A single long or fractional value used to suppress every number in the row.
    for n, window in ((15, 15), (16, 30), (30, 30), (31, 60), (60, 60)):
        values = [5.9, None, 0, 18.5, 123.4] + [11] * (n - 5)
        chart.setData(values)
        tiles = chart._tiles()
        painted.clear()
        with patch('widgets.trend_chart.QPainter', TilePainter):
            chart.grab()
        digits = [(pt, s) for pt, s in painted
                  if pt.y() < tiles[-1].bottom() and s.replace('.', '').isdigit()]
        expected = {15: ['5.9', '0', '18.5', '123.4'],
                    30: ['5.9', '0', '19', '123'],
                    60: ['6', '0', '19', '123']}[window]
        check(f'{n} minute slots share a single row',
              len(tiles) == window and all(a.center().x() < b.center().x()
                  and a.top() == b.top() for a, b in zip(tiles, tiles[1:])))
        check(f'{n} minute labels preserve zero and gaps',
              [s for _, s in digits] == expected + ['11'] * (n - 5))
        filled = [tile for tile, value in zip(tiles[-n:], values) if value is not None]
        check(f'{n} minute labels below the bars on one line',
              len({pt.y() for pt, _ in digits}) == 1 and
              all(abs(tile.center().x() - point.x()) < .01 and point.y() > chart._baseline() + 2
                  for tile, (point, _) in zip(filled, digits)))
    for slot in (0, 29, 30, 59, 1):
        QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=tiles[slot].center().toPoint())
        check(f'click minute {slot} in single row', chart._selected == slot)
    chart.setWindow(60)
    chart.setData([None, 0, 5.9])
    QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=tiles[-1].center().toPoint())
    painted.clear()
    with patch('widgets.trend_chart.QPainter', TilePainter):
        chart.grab()
    check('last minute detail keeps one decimal', chart._selected == 59 and
          any(' · 5.9 ' in label for _, label in painted))
    QTest.keyClick(chart, Qt.Key.Key_Left)
    check('select zero even with leading empty tiles', chart._selected == 58)
    chart.deleteLater()

def check_minute_colors():
    chart = TrendChart()
    chart.resize(750, 78)
    # Same seven fractional readings as the Mac regression, including two
    # reduced to the same digit in a narrow column but with distinct ink.
    values = [12.1, 6.3, 6.2, 5.1, 7.4, 11.4, 3.6, 0, 15, 20, None]
    chart.setData(values)
    mode = 'dark' if ui.T.DARK else 'light'
    expected = ['#a0d86e', '#f7a248', '#f7a048', '#f68955', '#f8b849', '#bfdb63',
                '#f17065', '#a63e53', '#65cb91', '#4bb9af']
    rows = []
    for window in (15, 30, 60):
        chart.setWindow(window)
        image = chart.grab().toImage()
        dpr = image.devicePixelRatio()
        # Read the middle of each four-pixel cap. The bar beneath is neutral.
        caps = chart._caps()[-len(values):]
        check(f'{mode} {window} only missing has no cap',
              [r is None for r in caps] == [v is None for v in values])
        row = [image.pixelColor(int(r.center().x() * dpr), int(r.center().y() * dpr)).name()
               if r is not None else None for r in caps]
        rows.append(row)
        check(f'{mode} {window} minute distinct rates, zero and gap', len(set(rows[-1])) == len(values))
        check(f'{mode} {window} cap colours match raw rates', row == expected + [None])
    check(f'{mode} colour independent of window size', rows[0] == rows[1] == rows[2])
    # Both full and partial history bubbles should match the minute cells.
    history = TimeBubbleChart()
    history.resize(840, 320)
    start = datetime(2026, 1, 1)
    history.set_data([
        dict(start=start + timedelta(days=i), end=start + timedelta(days=i+1),
             average=v, minutes=180, partial=bool(i % 2))
        for i, v in enumerate(values[:-1])
    ], 'day')
    history.grab()  # Lay out the scroll area's viewport without opening a window.
    canvas = history.canvas
    pixels = canvas.grab().toImage()
    ratio = pixels.devicePixelRatio()
    fills = [pixels.pixelColor(round(p.x()*ratio), round(p.y()*ratio)).name()
             for _, p, _ in canvas._hits]
    check(f'{mode} history bubbles match the minute cells', fills == expected)
    history.set_data([dict(start=start, end=start + timedelta(days=1),
                           average=1/30, minutes=30, total=1)], 'day')
    history._show_detail(0)
    check(f'{mode} positive history below half a tenth', '<0.1' in history.detail.text())
    history.deleteLater()
    stops = _scale(0, 100).stops()
    check(f'{mode} legend matches chart', len(stops) == 11 and
          all(_color(position * 20) == color for position, color in stops))
    check(f'{mode} ink saturates at 20', _color(27.4) == _color(20) != _color(19))
    chart.deleteLater()

def check_digit_positions(lang):
    # Compare painted punctuation, not just the rectangles of the controls.
    for label in (screen._frequency_value, screen._message_body, w.alert_strip._secs_lbl):
        font = QFontMetricsF(label.font(), label)
        check(f'{lang} tabular digits at {label.font().pixelSize()} px',
              len({font.horizontalAdvance(c) for c in '0123456789'}) == 1)
    samples = []
    for value, remaining in ((0., 0), (1.11, 671), (4.44, 884), (9.90, 599), (9.99, 599),
                             (10., 600), (99.99, 1199), (100., 1200)):
        metrics.setState(dict(base, no_blink=value, rolling_rate=round(value, 1),
                              microbreak_presence=PRESENCE_SECONDS-remaining), True, True, False)
        image = metrics.grab().toImage()
        ratio = image.devicePixelRatio()
        ring = metrics._ring_rect
        size = max(size for size, weight in metrics._fonts if weight == 500)
        font = QFontMetricsF(metrics._fonts[size, 500], metrics)
        suffix = '00 后提醒' if lang == 'zh' else '00'
        small = QFontMetricsF(metrics._fonts[13, 400], metrics)
        colon = metrics.width() - small.horizontalAdvance(suffix) - small.horizontalAdvance(':')/2
        def strip(x, y, width, height):
            return image.copy(round((x-width/2)*ratio), round(y*ratio),
                              round(width*ratio), round(height*ratio))
        samples.append((strip((metrics.width()-24)/4+font.horizontalAdvance('0')/2, ring.center().y()-25, 5, 31),
                        strip(ring.center().x()+font.horizontalAdvance('0')/2, ring.center().y()-25, 5, 31),
                        strip(colon, metrics.height()-46, 3, 17)))
    for name, frames in zip(('elapsed point', 'rate point', 'break colon'), zip(*samples)):
        ref = frames[0]
        colors = {ref.pixel(x, y) for x in range(ref.width()) for y in range(ref.height())}
        check(f'{lang} stable visible {name}', len(colors) > 1 and all(f == ref for f in frames))

def check_status_layout(name, expected, geometry):
    body=screen._message_body
    check(name+' fits fixed layout',
          all(lbl.fontMetrics().horizontalAdvance(expected)<=lbl.contentsRect().width()+1
              for lbl in (screen._status_lbl,w.sidebar._face_label))
          and body.heightForWidth(body.width())<=body.height()+1
          and (metrics.geometry().getRect(),screen._state_section.geometry().getRect())==geometry)

w=ui.DrylessApp(start_worker=False);w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating,True);w.show();w.resize(1100,700)
w._set_camera_state('running');w._accept_camera=True
base=dict(face=True, eye_ratio=.8, eye_open=True, rate=45., rolling_rate=45., rolling_valid_seconds=60., no_blink=9., reminder_elapsed=9., total=900, session_sec=4000, alert_level=0, microbreak_presence=300., minute_history=[12, 22], minute_valid_seconds=[60,60])
screen=w.monitor;metrics=screen.metrics
try:
    check_minute_tiles()
    from live_metrics import BlinkWindows
    windows = BlinkWindows(0)
    for second in range(61):
        actual = windows.sample(second, second <= 30, 0 < second <= 10)
    minute = actual['completed'][0]
    w._on_stats(dict(base, rolling_rate=actual['rate'], rolling_valid_seconds=actual['valid_seconds'],
        minute_history=[minute.blinks], minute_valid_seconds=[minute.valid_seconds]))
    check('10 blinks in 30 valid seconds ring equals 20', metrics.rate == 20)
    check('10 blinks in 30 valid seconds tile equals 20', screen.trend._data == [20])
    check('10 blinks in 30 valid seconds summary equals 20', screen._frequency_value.text() == '20.0')
    w._on_stats(dict(base, minute_history=[10, 8, 2, 0], minute_valid_seconds=[30, 60, 29.9, 30]))
    check('weighted mean includes a real zero but ignores short observations',
          screen._frequency_value.text() == '9.0' and screen.trend._data == [20, 8, None, 0])
    w._on_stats(dict(base, minute_history=[1, 2, 3], minute_valid_seconds=[30-1e-8, 30+1e-8, 29.999]))
    check('raw minute exposure includes both rounding boundaries',
          screen.trend._data == [2, 4, None] and screen._frequency_value.text() == '3.0')
    for blinks, expected_mean in ((1, '<0.1'), (2, '<0.1'), (3, '0.1'), (0, '0.0')):
        w._on_stats(dict(base, minute_history=[blinks] + [0]*29, minute_valid_seconds=[60]*30))
        check(f'30 min {blinks} blinks mean', screen._frequency_value.text() == expected_mean)
    panels = screen.rhythm, w.stats.rhythm
    roll = dict(base, minute_history=(9,) * 60, minute_valid_seconds=(60,) * 60,
                minute_times=tuple(f"23:{i:02}" for i in range(60)), last_minute_start=3600)
    changes = QSignalSpy(screen.rhythm.session.samplesChanged)
    w._on_stats(roll)
    for _ in range(100):
        w._on_stats(roll)
    check("No minute redraw on repeated frame snapshots", len(changes) == 1)
    w._on_stats(dict(roll, minute_times=roll["minute_times"][1:] + ("00:00",), last_minute_start=3660))
    check("Identical minute values still roll at midnight",
          len(changes) == 2 and all("00:00" in p.trend.accessibleDescription() for p in panels))
    for count, minutes in ((15, 15), (16, 30), (30, 30), (31, 60)):
        w._on_stats(dict(base, minute_history=(1,) * count, minute_valid_seconds=(0,) * count))
        check(f"Auto window includes {count} missing slots",
              all(p.mean.text() == "—" and p.trend.windowMinutes() == minutes for p in panels))
    w.stats.rhythm.buttons[30].click()
    screen.resetSession()
    check("Reset clears both charts and keeps the time choice",
          all(p.buttons[30].isChecked() and not p.trend._data for p in panels))
    screen.rhythm.buttons[None].click()
    rest = dict(base, eye_state='resting', display_eye_state='resting', resting=True,
                eye_open=False, alert_level=-1, no_blink=0, reminder_elapsed=0)
    for micro in (False, True):
        w._on_stats(dict(rest, rolling_rate=12.1, rolling_valid_seconds=30, microbreak_active=micro))
        check(f'rest keeps the observed rate during microbreak={micro}', metrics.rate == 12.1)
        w._on_stats(dict(rest, rolling_rate=None, rolling_valid_seconds=29.9, microbreak_active=micro))
        check(f'rest clears expired rate during microbreak={micro}', metrics._display_rate is None)
    w._on_stats(base);app.processEvents()
    check('uncapped rolling value',metrics.rate==45)
    check('arc stays on fixed scale above 40 with exact value',metrics._ring_scale==40 and metrics.rate==45)
    check('blink progress actual interval',metrics.blink_progress==.5)
    check('microbreak uses presence not runtime',metrics.break_progress==.25)
    for presence in (182, 182.25, PRESENCE_SECONDS-1, PRESENCE_SECONDS):
        w._on_stats(dict(base,microbreak_presence=presence))
        check(f'exact break countdown at {presence}s',metrics.break_remaining==PRESENCE_SECONDS-int(presence))
    w._on_stats(base)
    with patch.object(metrics,'update',wraps=metrics.update) as redraw:
        w._on_stats(dict(base,session_sec=4001,eye_ratio=.75))
        check('detector metadata alone skips metrics redraw',not redraw.called)
        w._on_stats(dict(base,no_blink=9.1))
        check('visible time change redraws metrics',redraw.called)
        check('elapsed updates only dirty the timer column',redraw.call_args.args ==
              (0,0,metrics.width()//2,metrics.height()-54))
        redraw.reset_mock()
        w._on_stats(dict(base,no_blink=9.1,rolling_rate=45.001,microbreak_presence=300.001))
        check('subpixel break and subdecimal rate changes do not repaint',not redraw.called
              and metrics.rate==45.001 and metrics.state['microbreak_presence']==300.001)
        w._on_stats(dict(base,no_blink=9.1,rolling_rate=45.1))
        check('visible ring change repaints all metrics',redraw.called and not redraw.call_args.args)
        w._on_stats(base)
    lights=(screen._status_dot,w.sidebar._face_dot,w.alert_strip._dot)
    clock=lights[0]._timer
    check('three alert lights share one active 33 ms timer',
          all(light._timer is clock for light in lights) and clock.isActive()
          and clock.interval()==33 and clock.receivers(clock.frame)==3)
    check('alert lights tick in phase with a 2.4 s period',
          QSignalSpy(clock.timeout).wait(500) and len({light._pulse() for light in lights})==1
          and lights[0]._pulse(1.2)==1 and lights[0]._pulse(2.4)==0)
    w._on_stats(dict(base,alert_level=-1))
    check('normal lights keep a 2.8 s period and hidden card leaves clock',
          clock.receivers(clock.frame)==2 and lights[0]._pulse(1.4)==1 and lights[0]._pulse(2.8)==0)
    def reading(t, value, **fields):
        data=dict(base,eye_state='open',measurement_valid=True,clock_running=True,
                  sample_time=t,no_blink=value,reminder_elapsed=value,alert_level=-1)
        data.update(fields)
        w._on_stats(data)
    with patch('widgets.monitor_metrics.monotonic') as now:
        receivers=clock.receivers(clock.timeout)
        now.return_value=1.
        reading(1.,1.)
        check('foreground timer moves on the first sample without changing the lights',
              metrics._clock.isActive() and metrics._clock.interval()==50
              and clock.receivers(clock.timeout)==receivers
              and abs(metrics._shown_seconds(1.016)-1.016)<1e-6)
        now.return_value=1.13
        reading(1.13,1.13)
        now.return_value=1.18
        check('elapsed rendering does not change rate or reminder clock',
              metrics.rate==45 and metrics.state['reminder_elapsed']==1.13
              and abs(metrics.blink_progress*18-1.18)<1e-6)
        with patch.object(metrics,'update',wraps=metrics.update) as redraw:
            reading(1.18,1.18)
            check('normal samples do not force duplicate paints',not redraw.called)
            now.return_value=1.19
            reading(1.19,0.,total=901)
            check('reset immediately dirties elapsed column',redraw.call_count==1
                  and redraw.call_args.args==(0,0,metrics.width()//2,metrics.height()-54))
        check('blink snaps both text and rail to zero immediately',
              metrics._shown_seconds(1.19)==metrics.blink_progress==0)
        check('rail advances before another camera update',
              abs(metrics._shown_seconds(1.24)-.05)<1e-6)
        # Exercise the actual painted labels, including full repaints between
        # samples. The ring must not leak an intermediate reading into text.
        def capture(t):
            now.return_value=t
            labels=[]
            class LabelPainter(QPainter):
                def drawText(self, *args):
                    if args[-1].replace('.','').isdigit():
                        labels.append(args[-1])
                    super().drawText(*args)
            with patch('widgets.monitor_metrics.QPainter', LabelPainter):
                metrics.grab()
            return labels
        check('zero keeps a single integer digit', capture(1.19)[0]=='0.0')
        check('timer and rate display one decimal', capture(1.29)==['0.1','45.0'])
        now.return_value=1.30
        reading(1.30,.11,rolling_rate=None)
        reading(1.30,.11,rolling_rate=20.)
        now.return_value=1.79
        reading(1.79,.60,rolling_rate=21.)
        check('live data stays exact while ring text is held for half a second',
              metrics.rate==21 and capture(1.79)==['0.6','20.0']
              and '20.0 /min' in metrics.accessibleDescription())
        now.return_value=1.80
        reading(1.80,.61,rolling_rate=22.)
        check('the newest live reading replaces skipped values',
              metrics._display_rate==22 and '22.0 /min' in metrics.accessibleDescription()
              and metrics._ring_clock.isActive() and metrics._ring_clock.interval()==50)
        check('ring moves smoothly, text only shows actual readings',
              metrics._arc_value(1.80)==20 and 20<metrics._arc_value(1.90)<22
              and metrics._arc_value(2.)==22 and capture(1.90)==['0.7','22.0'])
        now.return_value=2.
        metrics._tick_ring()
        check('ring stops at target', not metrics._ring_clock.isActive())
        reading(2.,.81,rolling_rate=None)
        check('missing data clears immediately',metrics._display_rate is None)
        reading(2.,.81,rolling_rate=0.)
        check('zero rate appears immediately after a gap',metrics._display_rate==0. and capture(2.)[-1]=='0.0')
        for fps in (15,24,30,60):
            start=2.
            now.return_value=start
            reading(start,0.,total=900+fps)
            last_sample=0.
            samples=[]
            for i in range(1,61):
                dt=i/60
                now.return_value=start+dt
                sample=math.floor(dt*fps)/fps
                if sample-last_sample>=.05:
                    reading(start+sample,sample,total=900+fps)
                    last_sample=sample
                samples.append(metrics._shown_seconds(now()))
            check(f'{fps} Hz samples keep the progress clock monotonic',
                  all(.009 < b-a < .025 for a,b in zip(samples,samples[1:])))
            check(f'{fps} Hz input shows all ten tenths once in order',
                  list(dict.fromkeys(f'{v:.1f}' for v in samples))==
                  [f'{i/10:.1f}' for i in range(11)])
        now.return_value=2.8
        reading(2.8,1.)
        now.return_value=2.85
        metrics.grab()
        reading(2.85,1.,eye_state='closed',clock_running=False)
        check('held bar and digits stay on the same frame',
              abs(metrics.blink_progress*18-1.05)<1e-6 and metrics.state['reminder_elapsed']==1.)
        for i,blocked in enumerate((dict(eye_state='unknown'),dict(clock_running=False),
                                    dict(measurement_valid=False),dict(microbreak_active=True),
                                    dict(eye_state='closed'),dict(face=False))):
            start=3.+i
            now.return_value=start
            reading(start,1.)
            now.return_value=start+.07
            reading(start+.07,1.07)
            now.return_value=start+.08
            reading(start+.08,1.07,**blocked)
            check(f'no motion across interruption {i}',
                  metrics._anchor is None and not metrics._clock.isActive()
                  and clock.receivers(clock.timeout)==receivers)
        now.return_value=10.
        reading(10.,1.)
        now.return_value=10.5
        reading(10.2,1.2)
        check('queued stale data does not run',metrics._anchor is None and not metrics._clock.isActive())
        now.return_value=10.62
        reading(10.62,1.62)
        now.return_value=10.73
        metrics._tick_elapsed()
        check('timer freezes after 100 ms without incoming frames',
              not metrics._clock.isActive() and abs(metrics._shown_seconds(50)-1.72)<1e-6
              and clock.receivers(clock.timeout)==receivers)
        now.return_value=10.74
        reading(10.74,1.74,rolling_rate=18.)
        check('changing rate starts a short transition',metrics._ring_clock.isActive())
    w._on_nav('settings');app.processEvents()
    check('hidden monitor has no elapsed or ring animation',metrics._anchor is None and not metrics._clock.isActive()
          and not metrics._ring_clock.isActive() and metrics._ring_transition is None
          and clock.receivers(clock.timeout)==receivers)
    check('hidden monitor leaves sidebar running alone',clock.receivers(clock.frame)==1 and lights[1]._animating)
    w._on_nav('monitor');w.showMinimized();app.processEvents()
    check('minimizing suspends clock',not clock.isActive())
    w.showNormal();app.processEvents()
    check('restore subscribes exactly once per visible light',clock.isActive() and clock.receivers(clock.frame)==2)
    w.hide();app.processEvents()
    with patch.object(metrics,'update',wraps=metrics.update) as redraw:
        w._on_stats(dict(base,rolling_rate=17.5))
        check('hidden window keeps data without animation or redraw',
              not clock.isActive() and not redraw.called and metrics.rate==17.5)
    w.show();app.processEvents()
    check('return to alert restores all three lights',clock.isActive() and clock.receivers(clock.frame)==3)
    w._on_stats(dict(base,no_blink=0,reminder_elapsed=0));check('blink resets progress',metrics.blink_progress==0)
    w._on_stats(dict(base,no_blink=80,reminder_elapsed=80));check('overdue saturates without looping',metrics.blink_progress==1)
    w._on_stats(dict(base,rolling_rate=None,rolling_valid_seconds=5));check('startup not fabricated zero',metrics.rate is None)
    w._on_stats(dict(base,rolling_rate=0));check('valid zero preserved',metrics.rate==0)
    w._on_stats(dict(base,face=False,eye_ratio=None));check('lost tracking neutral',metrics.rate is None and metrics.blink_progress==0)
    w.setPaused(True);w._on_stats(base);check('pause stops reminder bars but retains recording',metrics.rate==45 and metrics.blink_progress==0 and metrics.break_progress==0)
    check('paused lights are static',not clock.isActive())
    w.setPaused(False);w._on_stats(dict(base,microbreak_active=True));check('break suppresses blink progress',metrics.blink_progress==0)
    w._set_camera_state('off');check('camera off disables live display',metrics.rate is None and metrics.blink_progress==0 and metrics.break_progress==0)
    check('camera off stops shared timer',not clock.isActive())
    screen.setError('Camera unavailable (device 1)')
    previous_message=screen._message_body.text()
    screen.setError('Camera unavailable (device 2)')
    check('same short camera message exposes latest details',
          screen._message_body.text()==previous_message and 'device 2' in screen._message_body.accessibleDescription())
    w._set_camera_state('running');w._on_stats(dict(base,paused=False))
    geometries=[]
    for lang in ('zh','en'):
        config.LANGUAGE=lang;w._on_language_changed();app.processEvents()
        geometries.append((metrics.geometry().getRect(),screen._state_section.geometry().getRect()))
        check(lang+' ring fits',metrics.rect().contains(metrics._ring_rect.toAlignedRect()))
        check(lang+' ring clears break',metrics._ring_rect.bottom()<metrics._break_rect.top())
        check_digit_positions(lang)
        opened=dict(base,eye_state='open',measurement_valid=True,alert_level=-1)
        w._on_stats(opened)
        changes=QSignalSpy(screen.statusChanged)
        w._on_stats(dict(opened,eye_state='closed',eye_open=False,alert_level=2))
        check(lang+' short closure retains rate and hides stale alert',
              metrics.rate==45 and not w.alert_strip.isVisible())
        w._on_stats(opened)
        check(lang+' normal blink does not switch monitor or sidebar status',len(changes)==0)
        disp=ui.MonitorStatus()
        for i,raw in enumerate(('open','closed','opening','unknown','absent','unknown','open')):
            visible=disp.sample(i/10,ui.EyeState(raw)).value
            w._on_stats(dict(opened,eye_state=raw,display_eye_state=visible,eye_open=raw=='open',
                             face=raw!='absent',measurement_valid=raw not in ('absent','unknown'),
                             alert_level=1 if raw!='open' else -1,total=901))
            check(f'{lang} blink path {i} keeps status and rate steady',
                  len(changes)==0 and metrics.rate==45 and screen._status_lbl.text()==w.sidebar._face_label.text()
                  and not w.alert_strip.isVisible() and '901' in metrics.accessibleDescription())
        for raw in ('unknown','absent'):
            disp=ui.MonitorStatus()
            disp.sample(0,ui.EyeState.OPEN)
            visible=disp.sample(.8,ui.EyeState(raw)).value
            w._on_stats(dict(opened,eye_state=raw,display_eye_state=visible,eye_open=False))
            check(f'{lang} persistent {raw} still appears',
                  screen._status_key==('waiting' if raw=='unknown' else 'no_face') and metrics.rate is None)
        for eyes,zh,en in (
            ('absent','未识别到人脸','No face detected'),
            ('unknown','暂时看不清眼睛','Eyes not in clear view'),
            ('calibrating','正在校准','Calibrating'),
            ('resting','闭眼休息中','Resting'),
        ):
            expected=zh if lang=='zh' else en
            snapshot=dict(base,eye_state=eyes,face=eyes!='absent',eye_open=False,
                          measurement_valid=eyes=='resting',calibrating=eyes=='calibrating',
                          resting=eyes=='resting',no_blink=0,reminder_elapsed=0)
            w._on_stats(snapshot);app.processEvents()
            check(f'{lang} {eyes} shared status without blink alerts',
                  screen._status_lbl.text()==w.sidebar._face_label.text()==expected
                  and not w.alert_strip.isVisible() and metrics.blink_progress==0)
            body=screen._message_body
            check_status_layout(f'{lang} {eyes}',expected,geometries[-1])
            if eyes=='calibrating':
                check(lang+' calibration guidance',('自然睁眼' if lang=='zh' else 'Open your eyes naturally') in body.text())
            if eyes=='resting':
                check(lang+' rest guidance',('不会提醒眨眼' if lang=='zh' else 'No blink reminders') in body.text())
            w._on_stats(dict(snapshot,microbreak_active=True))
            check(f'{lang} {eyes} preserves microbreak',
                  screen._status_lbl.text()==('该起来活动一下了' if lang=='zh' else 'Time to move'))
            w.setPaused(True);w._on_stats(snapshot)
            check(f'{lang} {eyes} preserves pause',screen._status_key==w.sidebar._status_key=='paused')
            w.setPaused(False)
        title='实时眨眼与微休息' if lang=='zh' else 'Live blinks and microbreak'
        count=title+(' · 本次眨眼 900 次' if lang=='zh' else ' · Blinks this session 900')
        check(lang+' legacy snapshot keeps its accessible name',metrics.accessibleName()==title)
        for presence,eyes,side,zh,en in (
            ('person','absent',False,'在场，未见正脸','Present, no clear face'),
            ('away','absent',False,'未检测到人','No person detected'),
            ('checking','absent',False,'正在确认在场状态','Checking presence'),
            ('face','unknown',True,'等待恢复','Waiting to resume'),
            ('face','calibrating',False,'正在校准','Calibrating'),
            ('face','resting',True,'双眼已闭合','Eyes closed'),
            ('face','open',False,'监测中','Monitoring'),
            ('face','open',True,'侧视监测中','Side-view monitoring'),
        ):
            expected=zh if lang=='zh' else en
            name=f'{lang} {presence} {eyes} side={side}'
            snapshot=dict(opened,presence=presence,side_view=side,eye_state=eyes,display_eye_state=eyes,
                          face=presence=='face',eye_open=eyes=='open',measurement_valid=eyes in ('open','resting'),
                          alert_level=-1 if eyes=='open' else 2,no_blink=0,reminder_elapsed=0)
            w._on_stats(snapshot);app.processEvents()
            check(name+' shared status and accessible count',
                  screen._status_lbl.text()==w.sidebar._face_label.text()==expected
                  and metrics.accessibleName()==count and expected in metrics.accessibleDescription()
                  and not w.alert_strip.isVisible() and metrics.blink_progress==0)
            check(name+' separates blink tracking from microbreak presence',
                  metrics.ready==(eyes in ('open','resting')) and metrics.present==(presence in ('face','person')))
            check_status_layout(name,expected,geometries[-1])
        side_open=dict(opened,presence='face',side_view=True)
        w._on_stats(side_open)
        stable=QSignalSpy(screen.statusChanged)
        for stamp,eye,side in ((1.,'closed',False),(1.1,'open',False),(1.23,'open',False),
                               (1.26,'open',True),(1.3,'open',False),(1.46,'open',False)):
            w._on_stats(dict(side_open,eye_state=eye,eye_open=eye=='open',side_view=side,sample_time=stamp))
        check(lang+' side gaze survives blink and brief iris recovery',not len(stable) and screen._side_view)
        w._on_stats(dict(side_open,side_view=False,sample_time=1.5))
        check(lang+' sustained return to center clears gaze once',len(stable)==1 and not screen._side_view)
        w._on_stats(dict(side_open,sample_time=1.6))
        w._on_stats(dict(side_open,eye_state='unknown',side_view=False,sample_time=1.65))
        check(lang+' unavailable tracking never blocks on gaze grace',not screen._side_view and not metrics.ready)
        w._on_stats(side_open)
        changes=QSignalSpy(screen.statusChanged)
        disp=ui.MonitorStatus()
        with patch.object(metrics,'setAccessibleName',wraps=metrics.setAccessibleName) as rename:
            for i,raw in enumerate(('open','closed','opening','unknown','absent','open')):
                visible=disp.sample(i/10,ui.EyeState(raw)).value
                w._on_stats(dict(side_open,eye_state=raw,display_eye_state=visible,eye_open=raw=='open',
                                 side_view=raw=='open',face=raw!='absent',presence='checking' if raw=='absent' else 'face',
                                 measurement_valid=raw not in ('absent','unknown'),no_blink=i/10,
                                 alert_level=-1 if raw=='open' else 2))
                check(f'{lang} side-view blink {i} holds status without stale alert',
                      len(changes)==0 and metrics.rate==45 and not w.alert_strip.isVisible())
            check(lang+' live count name stays stable across frames',not rename.called)
            w._on_stats(dict(side_open,total=901))
            check(lang+' a blink updates the readable count once',
                  rename.call_count==1 and metrics.accessibleName()==count.replace('900','901'))
        w._on_stats(dict(side_open,alert_level=1))
        check(lang+' valid side-view alert still appears',screen._status_key=='alert_1' and w.alert_strip.isVisible())
        person=dict(opened,face=False,eye_open=False,eye_state='absent',presence='person',measurement_valid=False)
        w._on_stats(dict(person,microbreak_active=True))
        check(lang+' person preserves active microbreak',
              screen._status_lbl.text()==('该起来活动一下了' if lang=='zh' else 'Time to move'))
        w.setPaused(True);w._on_stats(person)
        check(lang+' person preserves manual pause',screen._status_key==w.sidebar._status_key=='paused')
        w.setPaused(False)
        w._set_camera_state('off')
        check(lang+' stopped session clears live count name',metrics.accessibleName()==title)
        w._set_camera_state('running')
    check('language does not move metrics',geometries[0]==geometries[1])
    screen.update_state(dict(base,eye_state='unknown',measurement_valid=True))
    check('explicit uncertainty overrides a measurable eye ratio',
          screen._status_key=='waiting' and metrics.rate is None and metrics.blink_progress==0)
    w._on_stats(dict(base, measurement_valid=False, calibrating=True, alert_level=2))
    check('calibration shown separately',screen._status_lbl.text()=='Calibrating' and not w.alert_strip.isVisible())
    w._on_stats(dict(base, measurement_valid=False, calibrating=False, alert_level=2))
    check('face present but eyes unclear stops blink alerts',
          screen._status_lbl.text()=='Eyes not in clear view' and not w.alert_strip.isVisible()
          and metrics.rate is None and metrics.blink_progress==0 and metrics.break_progress==.25)
    with patch.object(screen.trend,'setData',wraps=screen.trend.setData) as refresh:
        w._on_stats(base)
        w._on_stats(dict(base,no_blink=4.5))
        check('unchanged minutes skip trend rebuild',not refresh.called)
    w._on_stats(dict(base, eye_open=False, resting=True, no_blink=0, reminder_elapsed=0))
    check('closed eyes suppress even a stale alert', screen._status_lbl.text()=='Resting'
          and not w.alert_strip.isVisible() and metrics.blink_progress==0)
    w._on_stats(dict(base, eye_open=True, resting=False, no_blink=0, reminder_elapsed=0, alert_level=-1))
    check('reopening clears rest status', screen._status_lbl.text()=='Monitoring')
    with patch.object(config,'NO_BLINK_ALERT_SEC',60), patch.object(config,'ALERT_INTERVAL_SEC',3):
        for elapsed, expected in ((59,60),(60,63),(63,66),(75,66)):
            w._on_stats(dict(base,reminder_elapsed=elapsed))
            metrics.grab()
            check(f'one unambiguous marker at {elapsed}s',metrics._tick_labels==[expected])
    for width,height in ((1280,720),(640,480)):
        sample=QImage(width,height,QImage.Format.Format_RGB32)
        sample.fill(Qt.GlobalColor.gray)
        screen.camera.setFrame(sample)
        app.processEvents()
        app.processEvents()
        host=screen._camera_host
        stack=screen._camera_stack
        check(f'full {width} preview keeps its aspect ratio',
              stack.width()*height==stack.height()*width and host.rect().contains(stack.geometry()))
        check(f'full {width} preview centered',
              (stack.geometry().center()-host.rect().center()).manhattanLength()<=2)
    w._on_stats(base)
    newest = screen.trend._tiles()[-1].center().toPoint()
    with patch.object(QToolTip,'showText') as popup:
        QTest.mouseMove(screen.trend,newest);QTest.qWait(850)
        app.sendEvent(screen.trend,QHelpEvent(QEvent.Type.ToolTip,newest,screen.trend.mapToGlobal(newest)))
        check('rhythm hover has no popup',not popup.called and not QToolTip.isVisible())
        QTest.mouseClick(screen.trend,Qt.MouseButton.LeftButton,pos=newest)
        check('exact minute remains available inline',
              screen.trend._selected == screen.trend.windowMinutes()-1 and not popup.called)
        c=TimeBubbleChart();c.show();app.processEvents()
        app.sendEvent(c.legend,QHelpEvent(QEvent.Type.ToolTip,QPoint(20,20),c.legend.mapToGlobal(QPoint(20,20))))
        check('statistics legend has no hover popup',not popup.called and not QToolTip.isVisible())
        c.close();c.deleteLater()
    check_minute_colors()
    w._on_nav('settings')
    settings=w.settings
    settings._show_tab(2)
    app.processEvents()
    spin=settings._min_closed
    check('minimum starts on Auto',spin.value()==0 and spin.text()=='Auto')
    hint=settings._min_closed_hint
    auto=hint.text()
    w._on_stats(dict(base,sample_hz=20))
    check('sampling updates leave Auto unchanged',hint.text()==auto and spin.value()==0)
    spin.setFocus()
    QTest.keyClicks(spin,'120')
    QTest.keyClick(spin,Qt.Key.Key_Return)
    check('direct entry from Auto',spin.value()==120 and config.MIN_CLOSED_MS==120)
    check('manual time uses recent detector interval', '50 ms apart' in hint.text() and 'fps' not in hint.text())
    with patch('screens.settings.save_config') as save:
        w._on_stats(dict(base,sample_hz=15))
        check('sampling changes do not save or edit the threshold',
              '67 ms apart' in hint.text() and spin.value()==120 and not save.called
              and hint.fontMetrics().horizontalAdvance(hint.text())<=hint.width())
        w._set_camera_state('off')
        fallback=hint.text()
        check('camera off clears sample estimate', 'frames' not in fallback and 'fps' not in fallback
              and 'ms apart' not in fallback and '0 for Auto' in fallback and spin.accessibleDescription()==fallback)
        w._set_camera_state('running')
        for invalid in (0, -1, float('nan'), float('inf')):
            settings.setSampleRate(20)
            settings.setSampleRate(invalid)
            check(f'invalid rate {invalid} clears estimate',hint.text()==fallback)
    settings.setSampleRate(15)
    config.LANGUAGE='zh';w._on_language_changed();app.processEvents()
    check('translated interval fits and stays accessible', '约 67 毫秒' in hint.text()
          and hint.fontMetrics().horizontalAdvance(hint.text())<=hint.width()
          and spin.accessibleDescription()==hint.text())
    spin.stepUp()
    check('10 ms step without highlight',spin.value()==130 and not spin.lineEdit().hasSelectedText())
    spin.setValue(500)
    check('minimum duration cap',spin.value()==300 and config.MIN_CLOSED_MS==300)
    spin.setValue(0)
    config.LANGUAGE='zh'
    w._on_language_changed()
    check('localized Auto',spin.text()=='自动' and config.MIN_CLOSED_MS==0)
    settings._show_tab(1)
    app.processEvents()
    for mode in ('dark','light','system','light'):
        settings._appearance_buttons[mode].click()
        app.processEvents()
        check(mode+' is exclusive',config.THEME_MODE==mode and
              all(btn.isChecked()==(key==mode) for key,btn in settings._appearance_buttons.items()))
        check(mode+' preserves tab and camera',settings._tab_stack.currentIndex()==1 and w._camera_state=='running')
        check_minute_colors()
finally:
    w.close();w.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents();profile.cleanup()
out=ROOT/'qa-output/live';out.mkdir(parents=True,exist_ok=True)
(out/'report.json').write_text(json.dumps({'checks':checks,'hardware_used':False},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'checks':len(checks),'failed':[c for c in checks if not c['pass']]},ensure_ascii=False))
sys.exit(1 if any(not c['pass'] for c in checks) else 0)
