"""Offline integration checks. No account, webcam, actual login change or personal profile."""
from concurrent.futures import Future
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
profile = tempfile.TemporaryDirectory(prefix="dryless-privacy-")
os.environ["DRYLESS_DATA_DIR"] = profile.name
os.environ["QT_QPA_PLATFORM"] = "offscreen"
connections = []


def audit(event, args):
    if event in ("socket.connect", "socket.sendto", "socket.getaddrinfo"):
        connections.append(event)
        raise AssertionError(event)


sys.addaudithook(audit)
from PyQt6.QtCore import QCoreApplication, QEvent, Qt
from PyQt6.QtWidgets import QApplication, QDialog, QPushButton
from PyQt6.QtTest import QTest
from main import GLOBAL_QSS
import config
import history_store as history
import project_links
import startup
import update_check
import ui

app = QApplication([])
app.setStyle("Fusion")
ui.load_bundled_fonts()
app.setStyleSheet(GLOBAL_QSS)
checks = []


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append(name)


def settle():
    for _ in range(300):
        QTest.qWait(10)
        if page._job is None and w.stats._pending is None:
            return
    raise TimeoutError("History job did not complete")


def dialog():
    app.processEvents()
    choices = [box for box in w.findChildren(QDialog) if box.isVisible()]
    check("Only one confirmation", len(choices) == 1)
    return choices[0]


def choose(accept):
    box = dialog()
    if accept:
        box.findChildren(QPushButton)[-1].click()
    else:
        QTest.keyClick(box, Qt.Key.Key_Escape)
    settle()


def remaining():
    return [row[4] for row in history.export_rows(today.date()-timedelta(days=120), today.date())]


class Capture:
    data = b""

    def sendall(self, data):
        self.data += bytes(data)

    def makefile(self, *args, **kwargs):
        return io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")

    def close(self):
        pass


def capture_request():
    wire = Capture()

    def connect(conn):
        check("GitHub API only", (conn.host, conn.port) == ("api.github.com", 443))
        conn.sock = wire

    with patch("http.client.HTTPSConnection.connect", connect):
        update_check._fetch_release(threading.Event(), time.monotonic()+5)
    headers, body = wire.data.split(b"\r\n\r\n", 1)
    lines = headers.decode("ascii").split("\r\n")
    check("Constant GET path, no body or query", not body and
          lines[0] == "GET /repos/yuejianli-z/Dryless/releases/latest HTTP/1.1")
    check("Only fixed public request headers", sorted(lines[1:]) == sorted([
        "Host: api.github.com", "Accept-Encoding: identity",
        "User-Agent: Dryless-Update-Check", "Accept: application/vnd.github+json"]))


path = Path(config._CONFIG_FILE)
path.write_text(json.dumps({"HISTORY_RETENTION_DAYS": 30.4, "CAMERA_ENABLED_ON_START": "false",
                            "THEME_MODE": [], "OFFLINE_MODE": True}))
config.load_config()
check("Corrupt values cannot enable camera or retention", config.HISTORY_RETENTION_DAYS == 0
      and not config.CAMERA_ENABLED_ON_START and config.OFFLINE_MODE)
config.THEME_MODE = "dark"
config.LANGUAGE = "zh"
today = datetime.now()
w = ui.DrylessApp(start_worker=False)
w.show()
w._on_nav("settings")
s = w.settings
page = s.preferences
s._show_tab(3)
update = s.updates
try:
    with patch("http.client.HTTPSConnection") as http, patch.object(
            project_links.QDesktopServices, "openUrl") as browser:
        check("Offline from saved preference", not update._auto.isEnabled() and not update.action.isEnabled())
        check("Manual and scheduled updates blocked", not update.checker.check()
              and not update.checker.check(manual=True))
        try:
            update_check._fetch_release(threading.Event(), time.monotonic()+5)
        except TimeoutError:
            pass
        check("External links blocked", not project_links.open_project() and not project_links.open_issues())
        update._activate()
        page.switches["OFFLINE_MODE"].click()
        check("Online restores saved choice", update._auto.isEnabled() and update._auto.isChecked())
        token = threading.Event()
        update.checker._active = token
        page.switches["OFFLINE_MODE"].click()
        late = update_check.UpdateResult("available", True, "9.9.9", project_links.PROJECT_URL)
        update.checker._finish(token, late)
        update._receive(late)
        check("Cancellation rejects stale response", token.is_set() and not update.release)
        check("No network or browser", not http.called and not browser.called)
        check("Offline preference saved", json.loads(path.read_text())["OFFLINE_MODE"])
        page.switches["OFFLINE_MODE"].click()
    capture_request()
    with patch.object(startup, "is_supported", return_value=True), patch.object(
            startup, "is_enabled", return_value=False) as enabled, patch.object(
            startup, "set_enabled", return_value=True) as register:
        s.maybe_offer_autostart(w)
        check("Opt-in required", not register.called)
        enabled.return_value = True
        choose(True)
        s.maybe_offer_autostart(w)
        check("Explicit opt-in once", register.call_count == 1 and page.switches["START_MINIMIZED"].isEnabled()
              and not any(d.isVisible() for d in w.findChildren(QDialog)))
    page.camera[2].click()
    check("Launch selection leaves capture stopped", not w._accept_camera and
          config.CAMERA_ENABLED_ON_START and not config.REMEMBER_CAMERA)
    page.camera[1].click()
    check("Force off", not config.CAMERA_ENABLED_ON_START and not config.REMEMBER_CAMERA)
    page.camera[0].click()
    check("Remember current choice", config.REMEMBER_CAMERA and not config.CAMERA_ENABLED_ON_START)
    session = w.monitor.rhythm.session
    before_clear = dict(minute_history=(10,), minute_valid_seconds=(30,),
                        minute_times=("12:00",), last_minute_start=time.monotonic() - 70)
    session.update(before_clear)
    for age in (95, 36, 2):
        history.append_minute_async(age, age, today-timedelta(days=age), 50).result(timeout=3)
    for days, expected in [(1, [36, 2]), (2, [2])]:
        before = remaining()
        page.days[days].click()
        choose(False)
        check("No expiry on cancel", before == remaining())
        page.days[days].click()
        choose(True)
        check("Only approved expiry applied", remaining() == expected)
    page.days[0].click()
    settle()
    check("Longer retention needs no deletion", not config.HISTORY_RETENTION_DAYS and remaining() == [2])
    page.switches["SAVE_HISTORY"].click()
    settle()
    history.append_minute_async(11, 11, today, 55).result(timeout=3)
    check("No new history after disabling", remaining() == [2] and not config.SAVE_HISTORY)
    page.clear.click()
    choose(False)
    check("Cancel preserves records", remaining() == [2])
    strips = [w.monitor.trend, w.stats.rhythm.trend]
    check("Retention, stopping saves and cancelling clear keep live strips",
          all(chart._data == [20.] for chart in strips))
    page.clear.click()
    choose(True)
    check("Confirmed clear keeps preferences", remaining() == [] and not json.loads(path.read_text())["SAVE_HISTORY"])
    with patch.object(config, "save_config", return_value=False), patch.object(history, "apply_policy_async") as write:
        page.days[2].click()
        choose(True)
        check("Save failure cannot authorize deletion", not write.called and config.HISTORY_RETENTION_DAYS == 0)
    check("Clearing also clears both session strips", all(not chart._data for chart in strips))
    session.update(before_clear)
    check("Queued snapshots cannot restore cleared data", all(not chart._data for chart in strips))
    cutoff = history.history_cutoff()
    session.update(dict(minute_history=(10, 7, 4), minute_valid_seconds=(30, 60, 60),
                        minute_times=("12:00", "12:01", "12:02"), last_minute_start=cutoff + 20))
    check("Partial minute spanning clear is skipped even with saving off",
          all(chart._data == [4.] and chart._times == ["12:02"] for chart in strips))
    failed = Future()
    failed.set_exception(OSError("fixture failure"))
    with patch.object(history, "apply_policy_async", return_value=failed):
        page.days[1].click()
        choose(True)
    w._on_nav("stats")
    settle()
    check("Cleanup warning survives refresh", w.stats._maintenance_error and "清理" in w.stats._status.text())
    page.maintain_history()
    settle()
    check("Automatic cleanup retries and clears warning", not w.stats._maintenance_error)
    check("No Python network calls", not connections)
finally:
    w.close()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    profile.cleanup()
print(len(checks), "isolated privacy checks passed")
