"""Offline Windows release checks. All HTTP attempts are replaced with local fakes."""
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import update_check as uc


def installer(version="0.3.1", extension="exe", **changes):
    name = f"Dryless-{version}-Windows-x64.{extension}"
    return dict({
        "name": name, "state": "uploaded", "size": 314159,
        "browser_download_url": f"https://github.com/yuejianli-z/Dryless/releases/download/v{version}/{name}",
    }, **changes)


def release(version="0.3.1", **changes):
    return json.dumps(dict({
        "tag_name": "v" + version,
        "html_url": "https://github.com/yuejianli-z/Dryless/releases/tag/v" + version,
        "draft": False, "prerelease": False, "assets": [installer(version)],
    }, **changes)).encode()


class Response(io.BytesIO):
    def __init__(self, body, status=200, **headers):
        super().__init__(body)
        self.status = status
        self.headers = headers

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class ReleaseTests(unittest.TestCase):
    def test_numeric_stable_versions_and_preview(self):
        for version, local, status in (
            ("0.3.0", "0.3.0-preview.6", "available"),
            ("0.2.9", "0.3.0-preview.6", "current"),
            ("0.3.1", "0.3.1", "current"),
            ("0.3.9", "0.3.11", "current"),
            ("0.3.11", "0.3.9", "available"),
            ("1.0.0", "0.99.99", "available"),
        ):
            with self.subTest(version=version, local=local):
                result = uc._parse_release(release(version), local, True)
                self.assertEqual(result.status, status)
                self.assertEqual(result.url, uc._RELEASE_PREFIX + version if status == "available" else "")

    def test_only_a_matching_uploaded_windows_installer_enables_the_release_page(self):
        for extension in ("exe", "msi"):
            assets = [None, installer(size=0), installer(extension=extension)]
            result = uc._parse_release(release(assets=assets), "0.3.0", True)
            self.assertEqual(result, uc.UpdateResult("available", True, "0.3.1", uc._RELEASE_PREFIX + "0.3.1"))

    def test_missing_incomplete_or_unexpected_installer_does_not_offer_a_link(self):
        missing = json.loads(release())
        del missing["assets"]
        valid = installer()
        url = valid["browser_download_url"]
        mac = "Dryless-0.3.1-macOS-arm64.dmg"
        invalid = [
            None, 1, [], {}, valid, [None, False, "wrong"], [installer("0.3.2")],
            [installer(name=mac, browser_download_url=url.rsplit("/", 1)[0] + "/" + mac)],
            [installer(extension="dmg")],
            [installer(extension="zip")], [installer(state="starter")],
            [installer(name=valid["name"].replace("x64", "arm64"))],
        ]
        invalid += [[{k: v for k, v in valid.items() if k != key}] for key in valid]
        invalid += [[installer(size=value)] for value in (None, True, False, 0, -1, 1.5, "100")]
        invalid += [[installer(browser_download_url=value)] for value in (
            url.replace("https:", "http:"), url.replace("github.com", "example.org"),
            url.replace("yuejianli-z", "other"), url.replace("/v0.3.1/", "/v0.3.2/"),
            url.replace(".exe", ".msi"), url + "?download=1", url + "#fragment")]
        for body in [json.dumps(missing).encode()] + [release(assets=value) for value in invalid]:
            with self.subTest(body=body):
                result = uc._parse_release(body, "0.3.0", True)
                self.assertEqual(result.status, "no_package")
                self.assertFalse(result.url)

    def test_package_requirement_only_applies_to_an_upgrade(self):
        for remote in ("0.2.0", "0.3.0"):
            self.assertEqual(uc._parse_release(release(remote, assets=[]), "0.3.0", True).status, "current")
        preview = "0.3.0-preview.6"
        self.assertEqual(uc._parse_release(release("0.3.0", assets=[]), preview, True).status, "no_package")
        self.assertEqual(uc._parse_release(release("0.3.0"), preview, True).status, "available")

    def test_strict_repository_tag_and_metadata(self):
        malformed = [b"null", b"{}", b"[]", b"{", b"\xff", release(draft=True),
                     release(prerelease=True), release(prerelease="false"), release(draft=0)]
        malformed += [release(value) for value in (
            "0.3", "0.3.01", "0.3.2-beta.1", "0.3.2+tag", "0.3.2\n", "0.3.2.exe", "0.3.３")]
        malformed += [release(html_url=url) for url in (
            "https://example.org/", "https://github.com/other/Dryless/releases/tag/v0.3.1",
            "https://github.com@y.example/", uc._RELEASE_PREFIX + "0.3.2",
            uc._RELEASE_PREFIX + "0.3.1?redirect=evil", uc._RELEASE_PREFIX + "0.3.1/../file")]
        for body in malformed:
            with self.subTest(body=body), self.assertRaises(ValueError):
                uc._parse_release(body, "0.3.0", True)

    def test_fixed_endpoint_no_credentials_and_bounded_response(self):
        body = release()
        with patch("http.client.HTTPSConnection") as https:
            with self.assertRaises(TimeoutError):
                uc._fetch_release(threading.Event(), time.monotonic() - 1)
            https.assert_not_called()
        with patch("http.client.HTTPSConnection") as https:
            conn = https.return_value
            conn.getresponse.return_value = Response(body)
            self.assertEqual(uc._fetch_release(threading.Event(), time.monotonic() + 8), body)
            https.assert_called_once_with("api.github.com", timeout=8)
            conn.request.assert_called_once_with(
                "GET", "/repos/yuejianli-z/Dryless/releases/latest",
                headers={"User-Agent": "Dryless-Update-Check", "Accept": "application/vnd.github+json"})
            conn.close.assert_called_once()
        for bad in (
            Response(body, 302, Location="https://example.org/"),
            Response(body, 307, Location="https://github.com/"), Response(body, 403),
            Response(body, **{"Content-Length": str(uc._MAX_BYTES + 1)}),
            Response(body, **{"Content-Length": str(len(body) + 1)}),
            Response(body, **{"Content-Encoding": "gzip"}),
            Response(b"x" * (uc._MAX_BYTES + 1)),
        ):
            with patch("http.client.HTTPSConnection") as https:
                https.return_value.getresponse.return_value = bad
                with self.assertRaises(ValueError):
                    uc._fetch_release(threading.Event(), time.monotonic() + 8)
                self.assertEqual(https.return_value.request.call_count, 1)
                https.return_value.close.assert_called_once()


class CheckerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.results = []
        fake = patch.object(uc, "_fetch_release", return_value=release())
        self.fetch = fake.start()
        self.addCleanup(fake.stop)

    def checker(self, version="0.3.0"):
        checker = uc.UpdateChecker(version=version, data_dir=self.root)
        checker.finished.connect(self.results.append)
        self.addCleanup(checker.shutdown)
        return checker

    def wait(self, checker):
        until = time.monotonic() + 2
        while checker.busy and time.monotonic() < until:
            QTest.qWait(5)
        self.assertFalse(checker.busy)

    def test_preview_never_polls_but_manual_is_allowed(self):
        checker = self.checker("0.3.0-preview.6")
        self.assertTrue(checker.preview)
        self.assertFalse(checker.set_enabled(True))
        self.assertFalse(checker.check())
        self.fetch.assert_not_called()
        self.assertTrue(checker.check(manual=True))
        self.assertFalse(checker.check(manual=True))
        self.wait(checker)
        self.assertEqual(len(self.results), 1)
        self.assertEqual(self.results[0].status, "available")
        self.assertTrue(self.results[0].manual)

    def test_persistent_backoff_skip_and_opt_out(self):
        checker = self.checker()
        self.assertTrue(checker.enabled)
        with patch("update_check.time.time", return_value=1_800_000_000):
            self.assertTrue(checker.check())
            self.wait(checker)
            self.assertEqual(self.results.pop().version, "0.3.1")
            self.assertTrue(checker.skip("0.3.1"))
        checker = self.checker()
        with patch("update_check.time.time", return_value=1_800_086_399):
            self.assertFalse(checker.check())
        with patch("update_check.time.time", return_value=1_800_086_400):
            self.assertTrue(checker.check())
            self.wait(checker)
            self.assertFalse(self.results)
        self.assertTrue(checker.check(manual=True))
        self.wait(checker)
        self.assertEqual(self.results.pop().version, "0.3.1")
        self.assertTrue(checker.set_enabled(False))
        checker = self.checker()
        self.assertFalse(checker.enabled)
        self.assertFalse(checker.check())
        self.fetch.return_value = release("0.3.2")
        self.assertTrue(checker.check(manual=True))
        self.wait(checker)
        self.assertEqual(self.results.pop().version, "0.3.2")

    def test_missing_package_is_quiet_on_schedule_and_manual_retry_can_find_it(self):
        checker = self.checker()
        self.fetch.return_value = release(assets=[])
        self.assertTrue(checker.check())
        self.wait(checker)
        self.assertFalse(self.results)
        self.assertFalse(checker.check())
        self.assertTrue(checker.check(manual=True))
        self.wait(checker)
        result = self.results.pop()
        self.assertEqual((result.status, result.manual, result.url), ("no_package", True, ""))
        self.fetch.return_value = release(assets=[installer(extension="msi")])
        self.assertTrue(checker.check(manual=True))
        self.wait(checker)
        self.assertEqual(self.results.pop().status, "available")

    def test_failed_request_is_quiet_and_retried_only_on_demand(self):
        checker = self.checker()
        self.fetch.side_effect = TimeoutError("private details")
        self.assertTrue(checker.check())
        self.wait(checker)
        self.assertFalse(self.results)
        self.assertFalse(self.checker().check())
        self.assertTrue(checker.check(manual=True))
        self.wait(checker)
        self.assertEqual(self.results, [uc.UpdateResult("error", True)])

    def test_current_build_and_worker_start_failure(self):
        checker = self.checker()
        self.fetch.return_value = release("0.3.0")
        self.assertTrue(checker.check())
        self.wait(checker)
        self.assertFalse(self.results)
        self.assertTrue(checker.check(manual=True))
        self.wait(checker)
        self.assertEqual(self.results.pop(), uc.UpdateResult("current", True, "0.3.0"))
        with patch("threading.Thread.start", side_effect=RuntimeError):
            self.assertTrue(checker.check(manual=True))
            self.wait(checker)
        self.assertEqual(self.results.pop(), uc.UpdateResult("error", True))

    def test_skip_scope_does_not_hide_subsequent_release(self):
        checker = self.checker()
        self.assertTrue(checker.skip("0.3.1"))
        self.fetch.return_value = release("0.3.2")
        self.assertTrue(self.checker().enabled)
        self.assertTrue(checker.check())
        self.wait(checker)
        self.assertEqual(self.results.pop(), uc.UpdateResult("available", False, "0.3.2", uc._RELEASE_PREFIX + "0.3.2"))

    def test_unreadable_preferences_fail_closed(self):
        (self.root / "update-check.json").write_text("{broken", encoding="utf-8")
        checker = self.checker()
        self.assertFalse(checker.check())
        self.assertFalse(checker.skip("v0.3.1.exe"))
        with patch("update_check.os.replace", side_effect=PermissionError):
            self.assertFalse(checker.set_enabled(True))
            self.assertFalse(checker.check())
        self.fetch.assert_not_called()

    def test_timeout_shutdown_and_late_results(self):
        ready, resume, done = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(resume.set)
        ui_thread = threading.get_ident()
        seen = []

        def blocked(cancelled, deadline):
            seen.append(threading.get_ident())
            ready.set()
            resume.wait(2)
            done.set()
            return release()

        self.fetch.side_effect = blocked
        checker = self.checker()
        self.assertTrue(checker.check(manual=True))
        self.assertTrue(ready.wait(1))
        self.assertNotEqual(seen[0], ui_thread)
        checker._timeout()
        self.assertFalse(checker.busy)
        self.assertEqual(self.results, [uc.UpdateResult("error", True)])
        checker.shutdown()
        self.assertFalse(checker.check(manual=True))
        resume.set()
        self.assertTrue(done.wait(1))
        QTest.qWait(10)
        self.assertEqual(len(self.results), 1)

    def test_opt_out_cancels_queued_notification(self):
        checker = self.checker()
        self.assertTrue(checker.check())
        self.assertTrue(checker.set_enabled(False))
        QTest.qWait(15)
        self.assertFalse(checker.busy)
        self.assertFalse(self.results)

    def test_manual_click_joins_automatic_check(self):
        checker = self.checker()
        self.fetch.return_value = release("0.3.0")
        self.assertTrue(checker.check())
        self.assertTrue(checker.check(manual=True))
        self.assertFalse(checker.check(manual=True))
        self.wait(checker)
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual(self.results, [uc.UpdateResult("current", True, "0.3.0")])


if __name__ == "__main__":
    unittest.main()
