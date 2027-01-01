"""Real Qt/thread lifecycle with synthetic camera data; never opens hardware."""
import os, sys, tempfile, json, time, threading
from pathlib import Path
from unittest.mock import patch, MagicMock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
profile=tempfile.TemporaryDirectory(prefix='dryless-camera-qa-')
os.environ['DRYLESS_DATA_DIR']=profile.name
from PyQt6 import sip
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QWidget
from PyQt6.QtCore import Qt, QCoreApplication, QEvent
from PyQt6.QtTest import QTest
from PyQt6.QtGui import QIcon
import numpy as np
import ui, config
from widgets import soft_icon
from main import GLOBAL_QSS, create_tray
report={'checks':[], 'hardware_used':False}
def check(name, value):
 report['checks'].append({'name':name,'pass':bool(value)})
 if not value: raise AssertionError(name)
app=QApplication([]);app.setStyle('Fusion');app.setQuitOnLastWindowClosed(False)
ui.load_bundled_fonts();app.setFont(ui.fnt(13));app.setStyleSheet(GLOBAL_QSS)
def until(predicate):
 end=time.monotonic()+5
 while not predicate() and time.monotonic()<end:
  app.processEvents();QTest.qWait(10)
 check('async completion within 5 seconds',predicate())
class Capture:
 instances=[]
 fail_next=False
 def __init__(self,*args):
  self.released=False;self.instances.append(self)
 def set(self,*a):pass
 def isOpened(self):return True
 def read(self):
  time.sleep(.012)
  if self.fail_next:
   self.fail_next=False
   return False,None
  return True,np.zeros((480,640,3),dtype=np.uint8)
 def release(self):self.released=True
class Detector:
 fail=False;gate=None;instances=[]
 def __init__(self):
  if self.gate:self.gate.wait(3)
  self.released=False;self.blink_count=0;self.face_detected=True;self._ratio=.8;self._is_open=True
  self.instances.append(self)
 measurement_valid=True
 @property
 def eye_state(self):
  return ui.EyeState.OPEN if self.measurement_valid else ui.EyeState.ABSENT
 needs_fast_sample=False
 calibrating=False
 def should_sample(self,frame):return False
 def tracking_lost(self,now):
  self.face_detected=self.measurement_valid=False
  self.lost=True
 def process_frame(self,frame,**kwargs):
  if self.fail:raise RuntimeError('Injected detector failure')
  self.face_detected=self.measurement_valid=True
  self.blink_count+=1
  return frame,True,.1,None
 def release(self):self.released=True
window=None;tray=None
try:
 with patch('camera_access.camera_interfaces',return_value=True),patch('camera_access.access_denied',return_value=False),patch('blink_detector.BlinkDetector',Detector),patch('cv2.VideoCapture',Capture),patch.object(ui,'AlertManager',side_effect=lambda **k:MagicMock()),patch.object(ui.AUDIO,'stop') as stop_audio,patch.object(QSystemTrayIcon,'show'),patch.object(QSystemTrayIcon,'showMessage'):
  config.SOUND_ENABLED=False
  # A Python reference can outlive the native child of a deleted window.
  old_window=QWidget()
  stale=soft_icon.SoftIcon('eye',parent=old_window)
  old_window.deleteLater()
  QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
  check('Qt destroyed retained icon wrapper',sip.isdeleted(stale))
  soft_icon.set_camera_active(True)
  check('camera switch discards destroyed icon',stale not in soft_icon._LIVE_ICONS)
  soft_icon.set_camera_active(False)
  soft_icon._tinted_eye.cache_clear()
  for size in (23,31,64):
   soft_icon._brand_eye_pixmap(ui.T.BRAND,size,True)
  check('multiple icon sizes share one decoded and tinted image',soft_icon._tinted_eye.cache_info().misses==1)
  QTest.qWait(1200)
  check('timer frees originals without shutdown',soft_icon._tinted_eye.cache_info().currsize==0)
  window=ui.DrylessApp(start_worker=False);window.show()
  check('first install camera off',window._camera_state=='off' and not Capture.instances)
  tip=window.monitor.tips._icon
  chart=next(icon for icon in window.findChildren(soft_icon.SoftIcon) if icon._name=='chart')
  with patch.object(tip,'update',wraps=tip.update) as eye, patch.object(chart,'update',wraps=chart.update) as other:
   soft_icon.set_camera_active(True);soft_icon.set_camera_active(True)
   check('only camera-dependent icons refresh on change',eye.call_count==1 and not other.called)
   tip._name='eye_closed'
   soft_icon.set_camera_active(False)
   check('fixed closed eye does not follow camera changes',eye.call_count==1)
   tip._name='eye'
   original_mode=config.THEME_MODE
   window._apply_theme('light' if ui.T.DARK else 'dark')
   check('theme change refreshes fixed and dynamic glyphs',other.called and eye.call_count>1)
   window._apply_theme(original_mode)
  window.setCameraEnabled(False);window._start_worker()
  check('late startup honors explicit off',window._camera_state=='off' and not Capture.instances)
  window.setCameraEnabled(True)
  first=window.worker
  window.setCameraEnabled(True)
  check('double start keeps one worker',window.worker is first)
  until(lambda:window._camera_state=='running' and window.monitor._last_state is not None)
  check('only one capture',len(Capture.instances)==1)
  until(lambda:window.monitor.camera._frame is not None)
  tracking=[]
  first.stats.connect(lambda s: tracking.append(s['measurement_valid']))
  Capture.instances[-1].fail_next=True
  until(lambda:False in tracking and tracking[-1])
  check('one failed read suspends tracking and recovers without reopening',
        getattr(Detector.instances[-1],'lost',False) and len(Capture.instances)==1)
  arrivals = []
  first.frameReady.connect(lambda:arrivals.append(1))
  window.setPreviewVisible(False)
  QTest.qWait(100); arrivals.clear(); QTest.qWait(200)
  check('hidden preview never copied',not arrivals and window.monitor.camera._frame is None)
  window.setPreviewVisible(True)
  until(lambda:bool(arrivals))
  window._on_nav('stats'); QTest.qWait(100); arrivals.clear(); QTest.qWait(200)
  check('stats page suspends preview',not arrivals and window.monitor.camera._frame is None)
  window._on_nav('monitor'); until(lambda:bool(arrivals))
  check('hide keeps hardware',first.isRunning() and not Capture.instances[-1].released)
  window.setPaused(True)
  check('pause keeps capture running',first.isRunning() and window.monitor._paused)
  tray=create_tray(app,window,QIcon())
  check('tray mirrors pause',tray._actions['pause'].isChecked())
  window._tray_resident=True;window.close();app.processEvents()
  check('close hides instead of stopping',not window.isVisible() and first.isRunning())
  QTest.qWait(100); arrivals.clear(); QTest.qWait(200)
  check('tray suspends preview',not arrivals and window.monitor.camera._frame is None)
  tray._actions['show'].trigger();app.processEvents()
  check('tray restores window',window.isVisible())
  snapshot=dict(window.monitor._last_state)
  tray._actions['camera'].trigger()
  check('stop immediately clears frame',window.monitor.camera._frame is None)
  check('stop disables parallel restart',window._camera_state=='stopping')
  window.setCameraEnabled(True)
  check('stopping does not create second worker',window.worker is first)
  first.stats.emit(dict(snapshot,total=99999))
  until(lambda:window._camera_state=='off')
  check('hardware and detector released',Capture.instances[-1].released and Detector.instances[-1].released)
  check('late frame data ignored',window.monitor._last_state['total']!=99999)
  check('closed session summary frozen',window.monitor._last_state['total']==snapshot['total'])
  check('off pause unavailable',not tray._actions['pause'].isEnabled() and not window.monitor._pause_button.isEnabled())
  app.processEvents();QTest.qWait(80);app.processEvents()
  old_geometry={w:w.geometry() for w in (window.titlebar._camera_btn,window.titlebar._lang_btn,window.monitor._pause_button,window.monitor._sound_button)}
  for language in ('zh','en'):
   config.LANGUAGE=language;window._on_language_changed();app.processEvents();QTest.qWait(80);app.processEvents()
   check('language never restarts camera '+language,window._camera_state=='off' and len(Capture.instances)==1)
   report['geometry_'+language]=[(w.text(),rect.getRect(),w.geometry().getRect()) for w,rect in old_geometry.items()]
   check('stable control geometry '+language,all(w.geometry()==rect for w,rect in old_geometry.items()))
   for page in ('settings','stats','monitor'):window._on_nav(page)
  check('navigation never restarts camera',len(Capture.instances)==1)
  prior_models=len(Detector.instances)
  with patch('camera_access.camera_interfaces',return_value=False),patch.object(Capture,'isOpened',return_value=False):
   window.setCameraEnabled(True)
   until(lambda:window._camera_state=='error' and not window.worker.isRunning() and window.monitor._preview_button.isEnabled())
   check('no device distinguished',window.monitor._error=='camera:missing')
   check('no model loaded without a usable device',len(Detector.instances)==prior_models)
   check('failed camera attempts released',all(c.released for c in Capture.instances))
  window.monitor._preview_button.click()
  check('retry clears error',window.monitor._error is None and window._camera_state=='starting')
  check('new session clears counters immediately',window.monitor._last_state is None and sum(window.monitor._alert_counts)==0 and window.monitor.trend._data==[])
  until(lambda:window._camera_state=='running')
  check('new worker with pause preference',window.worker is not first and window.worker._paused)
  window.setCameraEnabled(False);until(lambda:window._camera_state=='off')
  # Cancel during detector initialization, before a camera handle exists.
  before=len(Capture.instances);Detector.gate=threading.Event()
  window.setCameraEnabled(True);QTest.qWait(30);window.setCameraEnabled(False);Detector.gate.set()
  until(lambda:window._camera_state=='off');Detector.gate=None
  check('startup cancellation cannot acquire camera',len(Capture.instances)==before)
  Detector.fail=True;window.setCameraEnabled(True)
  until(lambda:window._camera_state=='error' and not window.worker.isRunning())
  app.processEvents()
  check('exception releases capture',Capture.instances[-1].released)
  check('exception releases detector',Detector.instances[-1].released)
  check('retry exposed after cleanup',window.titlebar._camera_btn.isEnabled())
  Detector.fail=False;window.setCameraEnabled(True)
  until(lambda:window._camera_state=='running')
  check('retry actually starts new session',not Capture.instances[-1].released)
  window.requestQuit();app.processEvents()
  check('quit releases capture',all(c.released for c in Capture.instances))
  check('quit stops worker',not window.worker.isRunning())
  check('stop cancels shared audio',stop_audio.call_count>=4)
  check('full-size artwork expires',soft_icon._tinted_eye.cache_info().currsize==0)
except BaseException:
 import traceback;report['error']=traceback.format_exc()
finally:
 if window:
  window._tray_resident=False;window._quit_requested=False;window.close();app.processEvents()
 if tray:tray.hide()
 out=ROOT/'qa-output'/'camera-controls.json';out.parent.mkdir(exist_ok=True);out.write_text(json.dumps(report,indent=2),encoding='utf-8')
 # Flush native destruction before interpreter shutdown (there is no app.exec).
if tray:
 tray.hide();tray.setContextMenu(None);tray.deleteLater()
if window:
 window.deleteLater()
QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
app.processEvents()
print(json.dumps(report,ensure_ascii=False))
sys.exit(1 if report.get('error') or any(not c['pass'] for c in report['checks']) else 0)
