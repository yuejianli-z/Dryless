"""No registry changes, real login directory, capture hardware or personal data."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from PyQt6.QtCore import QCoreApplication, QEvent
from PyQt6.QtGui import QIcon
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QSystemTrayIcon

import lifecycle
import startup


class LoginTests(unittest.TestCase):
    def test_temporary_launch_paths_include_short_names_and_redirects(self):
        # Simulate a Windows volume even when the runner has 8.3 names disabled.
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            long, short = base / "Temporary Files", base / "TEMPOR~1"
            outside = base / "Portable" / "Dryless.exe"
            redirected = long / "junction" / "Dryless.exe"
            canonical = {short: long, short / "Dryless.exe": long / "Dryless.exe",
                         redirected: outside}
            with patch.object(startup.sys, "platform", "win32"), \
                    patch.object(startup.sys, "frozen", True, create=True), \
                    patch.object(startup, "PREVIEW", False), \
                    patch.object(Path, "resolve", lambda p: canonical.get(p, p)), \
                    patch.dict(os.environ, DRYLESS_DATA_DIR="", TEMP="", TMP=""):
                for kind in ("TEMP", "TMP", "_MEIPASS"):
                    for root in (long, short):
                        for exe in (long / "Dryless.exe", short / "Dryless.exe",
                                    outside, base / "Temporary Files 2" / "Dryless.exe"):
                            with self.subTest(kind=kind, root=root, exe=exe), \
                                    patch.dict(os.environ, {kind: str(root)} if kind != "_MEIPASS" else {}), \
                                    patch.object(sys, "_MEIPASS", str(root) if kind == "_MEIPASS" else None, create=True), \
                                    patch.object(sys, "executable", str(exe)):
                                self.assertEqual(startup.is_supported(), exe.parent not in (short, long))
                with patch.dict(os.environ, TEMP=str(long)), patch.object(sys, "executable", str(redirected)):
                    self.assertFalse(startup.is_supported())
                with patch.object(sys, "executable", str(outside)), patch.object(Path, "resolve", side_effect=OSError):
                    self.assertFalse(startup.is_supported())

    def test_installed_short_path_chooses_msi_owned_shortcut(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            installed = root / "Programs" / "Dryless" / "Dryless.exe"
            alias = root / "PROGRA~1" / "Dryless" / "Dryless.exe"
            with patch.dict(os.environ, LOCALAPPDATA=folder), \
                    patch.object(sys, "executable", str(alias)), \
                    patch.object(Path, "resolve", lambda p: installed if p == alias else p), \
                    patch.object(startup.ct, "windll", create=True) as api:
                def fake_folder(_owner, _id, _token, _flags, output):
                    output.value = folder
                    return 0
                api.shell32.SHGetFolderPathW.side_effect = fake_folder
                self.assertEqual(startup._shortcut_path(), root / startup.INSTALLED_LINK)
                sys.executable = str(root / "Portable.exe")
                self.assertEqual(startup._shortcut_path(), root / startup.PORTABLE_LINK)

    def test_shortcut_verifies_file_identity_not_path_spelling(self):
        with tempfile.TemporaryDirectory() as root:
            exe = Path(root) / "Dryless.exe"
            alias = Path(root) / "Alias.exe"
            other = Path(root) / "Other.exe"
            exe.touch()
            alias.hardlink_to(exe)
            other.touch()
            with patch.object(sys, "executable", str(alias)), \
                    patch.object(startup, "_owned_target", side_effect=[exe, other, None]):
                self.assertTrue(startup._targets_current_executable("test.lnk"))
                self.assertFalse(startup._targets_current_executable("test.lnk"))
                self.assertFalse(startup._targets_current_executable("test.lnk"))

    def test_development_preview_and_isolated_profiles_cannot_register(self):
        with patch.object(startup, "_shortcut_path") as lookup, \
                patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "executable", r"E:\Program Files\Dryless.exe"), \
                patch.dict(os.environ, DRYLESS_DATA_DIR="isolated"):
            self.assertFalse(startup.set_enabled(True))
            self.assertFalse(startup.is_enabled())
            os.environ.pop("DRYLESS_DATA_DIR")
            with patch.object(startup, "PREVIEW", True):
                self.assertFalse(startup.set_enabled(True))
            with patch.object(sys, "frozen", False):
                self.assertFalse(startup.is_supported())
            with patch.object(sys, "_MEIPASS", r"E:\Program Files", create=True):
                self.assertFalse(startup.is_supported())
            lookup.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows Shell")
    def test_opt_in_moved_executable_and_foreign_shortcut(self):
        with tempfile.TemporaryDirectory(prefix="dryless test ") as root:
            path = Path(root) / "mock-login.lnk"
            first, second = (Path(root) / name for name in ("Dryless test.exe", "Moved.exe"))
            first.touch()
            with patch.object(startup, "_shortcut_path", return_value=path), \
                    patch.object(startup, "is_supported", return_value=True), \
                    patch.object(sys, "executable", str(first)):
                self.assertFalse(startup.is_enabled())
                self.assertFalse(path.exists())
                self.assertTrue(startup.set_enabled(True))
                self.assertTrue(startup._shell_link(path).samefile(first))
                first.rename(second)
                sys.executable = str(second)
                self.assertFalse(startup.is_enabled())
                self.assertTrue(startup.set_enabled(True))
                self.assertTrue(startup.is_enabled())
                self.assertTrue(startup.set_enabled(False))
                self.assertFalse(path.exists())
                path.write_bytes(b"Unrelated data")
                self.assertFalse(startup.set_enabled(True))
                self.assertFalse(startup.set_enabled(False))
                self.assertEqual(path.read_bytes(), b"Unrelated data")

    @unittest.skipUnless(sys.platform == "win32", "Windows Shell")
    def test_installed_and_portable_share_one_login_setting(self):
        with tempfile.TemporaryDirectory(prefix="dryless login ") as root:
            installed = Path(root) / startup.INSTALLED_LINK
            portable = Path(root) / startup.PORTABLE_LINK
            first, second = (Path(root) / name for name in ("Dryless.exe", "Portable.exe"))
            first.touch()
            second.touch()
            with patch.object(startup, "_shortcut_path", return_value=installed) as select, \
                    patch.object(startup, "is_supported", return_value=True), \
                    patch.object(sys, "executable", str(first)):
                self.assertTrue(startup.set_enabled(True))
                select.return_value, sys.executable = portable, str(second)
                self.assertTrue(startup.is_enabled())
                self.assertTrue(startup.set_enabled(True))
                self.assertFalse(installed.exists())
                self.assertTrue(startup._shell_link(portable).samefile(second))
                select.return_value, sys.executable = installed, str(first)
                self.assertTrue(startup.is_enabled())
                self.assertTrue(startup.set_enabled(True))
                self.assertFalse(portable.exists())
                self.assertTrue(startup._shell_link(installed).samefile(first))
                # Simulate duplicates left by an older build.
                sys.executable = str(second)
                startup._shell_link(portable, write=True)
                self.assertTrue(startup.set_enabled(False))
                self.assertFalse(installed.exists())
                self.assertFalse(portable.exists())
                self.assertFalse(startup.is_enabled())
                # A colliding filename is not evidence of ownership.
                portable.write_bytes(b"Other application")
                sys.executable = str(first)
                self.assertTrue(startup.set_enabled(True))
                self.assertTrue(startup.set_enabled(False))
                self.assertEqual(portable.read_bytes(), b"Other application")


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                os.environ, DRYLESS_DATA_DIR=folder, QT_QPA_PLATFORM="offscreen"):
            import ui
            cls.ui = ui
            cls.app = QApplication.instance() or QApplication([])
            ui.load_bundled_fonts()

    def setUp(self):
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        self.enterContext(patch.dict(os.environ, DRYLESS_DATA_DIR=profile.name))
        self.enterContext(patch.multiple(
            self.ui.config, DATA_DIR=profile.name, _CONFIG_FILE=str(Path(profile.name) / "config.json"),
            LANGUAGE="en", PAUSE_ON_LOCK=True, RESUME_ON_UNLOCK=True, CLOSE_TO_TRAY=True,
            REMEMBER_CAMERA=True, CAMERA_ENABLED_ON_START=False, AUTOSTART_ASKED=False,
            OFFLINE_MODE=False))
        self.enterContext(patch.object(self.ui, "AUDIO"))
        self.start = self.enterContext(patch.object(self.ui.DetectorWorker, "start"))
        self.window = self.ui.DrylessApp(start_worker=False)
        self.addCleanup(self.dispose)

    def dispose(self):
        self.window._tray_resident = False
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_lock_during_capture_then_sleep_and_user_switch(self):
        w = self.window
        w.setCameraEnabled(True)
        w.worker.captureReady.emit()
        w.setPaused(True)
        previous = w.worker
        with patch.object(previous, "isRunning", return_value=True):
            w.session_changed("lock", True)
            self.assertTrue(previous._stop_requested.is_set())
            w.session_changed("sleep", True)
            w.session_changed("disconnected", True)
            w.session_changed("sleep", False)
            w.session_changed("lock", False)
            self.assertEqual(w._camera_state, "stopping")
            w.session_changed("disconnected", False)
            self.assertEqual(self.start.call_count, 1)
        w._camera_finished(previous)
        self.assertEqual(self.start.call_count, 2)
        self.assertIsNot(w.worker, previous)
        self.assertTrue(w.worker._paused)
        self.assertTrue(self.ui.config.CAMERA_ENABLED_ON_START)
        w.session_changed("lock", False)
        self.assertEqual(self.start.call_count, 2)

    def test_off_and_disabled_resume_never_reopen(self):
        w = self.window
        w.session_changed("lock", True)
        w.session_changed("lock", False)
        self.start.assert_not_called()
        self.ui.config.RESUME_ON_UNLOCK = False
        w.setCameraEnabled(True)
        w.session_changed("lock", True)
        w.session_changed("lock", False)
        self.start.assert_called_once()
        self.assertEqual(w._camera_state, "off")
        self.assertTrue(self.ui.config.CAMERA_ENABLED_ON_START)

    def test_lock_cancels_pending_start(self):
        w = self.window
        self.ui.config.CAMERA_ENABLED_ON_START = True
        w._pending_start = True
        w.session_changed("lock", True)
        w._start_worker()
        w.toggleCamera()
        w.session_changed("lock", False)
        self.start.assert_not_called()

    def test_offline_stays_effective_across_navigation_and_translation(self):
        import project_links
        w = self.window
        switch = w.settings.preferences.switches["OFFLINE_MODE"]
        with patch.object(project_links.QDesktopServices, "openUrl") as browser:
            switch.click()
            self.assertTrue(self.ui.config.OFFLINE_MODE)
            w._on_nav("settings")
            w._on_language_changed()
            w._on_nav("stats")
            for button in (w.sidebar._project_button, w.settings._project_link, w.settings._feedback_link):
                self.assertFalse(button.isEnabled())
                button.click()
            self.assertTrue(w.sidebar._star_prompt.done)
            self.assertFalse(project_links.open_project())
            self.assertFalse(project_links.open_issues())
            browser.assert_not_called()
            switch.click()
            self.assertTrue(w.sidebar._project_button.isEnabled())
            self.assertFalse(w.sidebar._star_prompt.done)

    def test_login_prompt_requires_valid_visible_measurement_and_is_dismissed_on_hide(self):
        w = self.window
        state = dict(face=True, eye_open=True, eye_ratio=.8, measurement_valid=True,
                     alert_level=-1, no_blink=0, total=0, rate=0)
        with patch.object(startup, "is_supported", return_value=True), \
                patch.object(startup, "is_enabled", return_value=False), \
                patch.object(startup, "set_enabled") as register:
            w.setCameraEnabled(True)
            w.worker.captureReady.emit()
            w._on_stats(state)
            w.show()
            w._on_stats(dict(state, measurement_valid=False))
            self.assertFalse(self.ui.config.AUTOSTART_ASKED)
            w._on_stats(state)
            self.assertTrue(self.ui.config.AUTOSTART_ASKED)
            choices = [d for d in w.findChildren(QDialog) if d.isVisible()]
            self.assertEqual(len(choices), 1)
            w._tray_resident = True
            w.close()
            self.assertFalse(choices[0].isVisible())
            w.show()
            w._on_stats(state)
            self.assertFalse(any(d.isVisible() for d in w.findChildren(QDialog)))
            register.assert_not_called()

    def test_manual_stop_wins_over_delayed_start_and_resume(self):
        w = self.window
        self.ui.config.REMEMBER_CAMERA = False
        self.ui.config.CAMERA_ENABLED_ON_START = True
        w._pending_start = True
        w.setCameraEnabled(False)
        w._start_worker()
        self.start.assert_not_called()
        w.setCameraEnabled(True)
        w.session_changed("lock", True)
        w.setCameraEnabled(False)
        w.session_changed("lock", False)
        self.start.assert_called_once()
        self.assertTrue(self.ui.config.CAMERA_ENABLED_ON_START)

    def test_failed_save_still_stops_camera_and_warns_about_restart(self):
        w = self.window
        w.setCameraEnabled(True)
        with patch.object(self.ui.config, "save_config", return_value=False):
            w.setCameraEnabled(False)
        self.assertFalse(w._accept_camera)
        self.assertIn("may start next time", w.monitor._message_body.text())
        w.settings.preferences.camera[1].click()
        self.assertFalse(w.monitor.camera_preference_failed)
        self.assertNotIn("may start next time", w.monitor._message_body.text())

    def test_background_keeps_detection_and_tray_explains_pause(self):
        from main import create_tray
        w = self.window
        with patch.object(QSystemTrayIcon, "show"), patch.object(QSystemTrayIcon, "showMessage"):
            tray = create_tray(self.app, w, QIcon())
            w._tray_resident = True
            w.show()
            w.setCameraEnabled(True)
            w.worker.captureReady.emit()
            w.close()
            self.assertFalse(w.isVisible())
            self.assertFalse(w.worker._preview_enabled)
            self.assertFalse(w.worker._stop_requested.is_set())
            tray._actions["pause"].trigger()
            self.assertIn("Monitoring continues", tray._actions["status"].text())
            tray._actions["show"].trigger()
            self.assertTrue(w.isVisible())
            self.ui.config.CLOSE_TO_TRAY = False
            with patch.object(self.app, "quit") as quit_app:
                w.close()
                quit_app.assert_called_once()
            self.assertTrue(w.worker._stop_requested.is_set())
            tray.setContextMenu(None)

    def test_windows_power_and_remote_notifications(self):
        window = Mock()
        message = wintypes.MSG()
        with patch.object(lifecycle, "session_available", return_value=True):
            for kind, event in ((0x2B1, 4), (0x218, 4), (0x218, 18), (0x2B1, 3), (0x218, 7)):
                message.message, message.wParam = kind, event
                lifecycle.handle_message(window, ctypes.addressof(message))
        self.assertEqual([call.args for call in window.session_changed.call_args_list], [
            ("disconnected", True), ("sleep", True), ("disconnected", False), ("sleep", False)])

    @unittest.skipUnless(sys.platform == "win32", "Windows named event")
    def test_second_launch_activates_existing_window_unless_login(self):
        name = "Local\\Dryless.QA." + uuid4().hex
        owner = lifecycle.SingleInstance(True, name)
        self.addCleanup(owner.close)
        self.assertTrue(owner.primary)
        self.assertFalse(lifecycle.SingleInstance(True, name).primary)
        activate = Mock()
        owner.listen(self.window, activate)
        QTest.qWait(25)
        activate.assert_not_called()
        self.assertFalse(lifecycle.SingleInstance(False, name).primary)
        QTest.qWait(50)
        activate.assert_called_once()
        owner.close()
        replacement = lifecycle.SingleInstance(False, name)
        self.addCleanup(replacement.close)
        self.assertTrue(replacement.primary)
