"""Optional, read-only GitHub release check. No installer, credentials or telemetry."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import weakref

from PyQt6.QtCore import QObject, QTimer, Qt, pyqtSignal, pyqtSlot

from version import VERSION


def _offline():
    import config
    return config.OFFLINE_MODE


_API_HOST = "api.github.com"
_API_PATH = "/repos/yuejianli-z/Dryless/releases/latest"
_RELEASE_PREFIX = "https://github.com/yuejianli-z/Dryless/releases/tag/v"
_MAX_BYTES = 256 * 1024
_TIMEOUT = 8
_DAY = 24 * 60 * 60
_STABLE = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")


@dataclass(frozen=True)
class UpdateResult:
    status: str
    manual: bool
    version: str = ""
    url: str = ""


def _version(value):
    if isinstance(value, str) and _STABLE.fullmatch(value):
        return tuple(int(part) for part in value.split("."))
    raise ValueError("Expected a stable release number")


def _has_windows_package(assets, version):
    if not isinstance(assets, list):
        return False
    names = (f"Dryless-{version}-Windows-x64.exe", f"Dryless-{version}-Windows-x64.msi")
    prefix = f"https://github.com/yuejianli-z/Dryless/releases/download/v{version}/"
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("state") != "uploaded":
            continue
        name, size = asset.get("name"), asset.get("size")
        if (name in names and type(size) is int and size > 0
                and asset.get("browser_download_url") == prefix + name):
            return True
    return False


def _parse_release(body, local, manual):
    if len(body) > _MAX_BYTES:
        raise ValueError("Oversized release data")
    item = json.loads(body.decode("utf-8"))
    if not isinstance(item, dict) or item.get("draft") is not False or item.get("prerelease") is not False:
        raise ValueError("Expected a public stable release")
    tag = item.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError("Invalid release tag")
    version = tag[1:]
    remote = _version(version)
    url = _RELEASE_PREFIX + version
    if item.get("html_url") != url:
        raise ValueError("Unexpected release address")
    base, preview, _ = local.partition("-")
    current = _version(base)
    if remote > current or (remote == current and preview):
        # Validate the manifest only. The app never requests an installer.
        if not _has_windows_package(item.get("assets"), version):
            return UpdateResult("no_package", manual)
        return UpdateResult("available", manual, version, url)
    return UpdateResult("current", manual, version)


def _fetch_release(cancelled, deadline):
    # HTTPSConnection neither follows redirects nor consults browser cookies,
    # proxy credentials or a GitHub login. The request is identical on all PCs.
    from http.client import HTTPSConnection

    if cancelled.is_set() or _offline() or time.monotonic() >= deadline:
        raise TimeoutError
    conn = HTTPSConnection(_API_HOST, timeout=_TIMEOUT)
    try:
        conn.request("GET", _API_PATH, headers={
            "User-Agent": "Dryless-Update-Check",
            "Accept": "application/vnd.github+json",
        })
        with conn.getresponse() as response:
            if response.status != 200 or response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("Unexpected release response")
            length = response.getheader("Content-Length")
            if length is not None and not 0 <= int(length) <= _MAX_BYTES:
                raise ValueError("Invalid release size")
            data = bytearray()
            while True:
                if cancelled.is_set() or _offline() or time.monotonic() >= deadline:
                    raise TimeoutError
                chunk = response.read1(min(16384, _MAX_BYTES + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > _MAX_BYTES:
                    raise ValueError("Oversized release data")
            if length is not None and len(data) != int(length):
                raise ValueError("Incomplete release data")
            return data
    finally:
        conn.close()


def _run_check(owner, token, deadline, local, manual):
    try:
        result = _parse_release(_fetch_release(token, deadline), local, manual)
    except Exception:
        # Never put remote text, system exception details or local paths in the UI.
        result = UpdateResult("error", manual)
    target = owner()
    if target is not None and not token.is_set():
        try:
            target._completed.emit(token, result)
        except RuntimeError:
            pass  # The Qt window was deleted while the request was in flight.


class UpdateChecker(QObject):
    """Call check() from the GUI thread. Only finished delivers a user-visible result."""

    finished = pyqtSignal(object)
    clearAvailable = pyqtSignal()
    _completed = pyqtSignal(object, object)

    def __init__(self, parent=None, *, version=VERSION, data_dir=None):
        super().__init__(parent)
        if data_dir is None:
            import config
            data_dir = config.DATA_DIR
        self._file = Path(data_dir) / "update-check.json"
        self._version = version
        self._stopped = False
        self._active = None
        self._manual = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._timeout)
        self._completed.connect(self._finish, Qt.ConnectionType.QueuedConnection)
        self._enabled, self._skipped, self._last = self._load()

    @property
    def preview(self):
        return not bool(_STABLE.fullmatch(self._version))

    @property
    def busy(self):
        return self._active is not None

    @property
    def enabled(self):
        return not self.preview and self._enabled

    def _load(self):
        try:
            with self._file.open("rb") as f:
                data = json.loads(f.read(4097))
            if not isinstance(data, dict):
                raise ValueError
            last = data.get("last_check", 0)
            skipped = data.get("skipped", "")
            if type(last) is not int or last < 0:
                raise ValueError
            if skipped != "":
                _version(skipped)
            return data.get("enabled") is True, skipped, last
        except FileNotFoundError:
            return not self.preview, "", 0
        except (OSError, ValueError, RecursionError):
            # An unreadable preference may represent an opt-out.
            return False, "", 0

    def _save(self, enabled, skipped, last):
        pending = None
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self._file.parent,
                                             delete=False) as output:
                pending = Path(output.name)
                json.dump({"enabled": enabled, "skipped": skipped, "last_check": last}, output)
            os.replace(pending, self._file)
        except OSError:
            if pending is not None:
                try:
                    pending.unlink(missing_ok=True)
                except OSError:
                    pass
            return False
        self._enabled, self._skipped, self._last = enabled, skipped, last
        return True

    def set_enabled(self, enabled):
        if self.preview or type(enabled) is not bool:
            return False
        if not enabled:
            self._enabled = False
            if self.busy and not self._manual:
                self._cancel()
        return self._save(enabled, self._skipped, self._last)

    def skip(self, version):
        if not isinstance(version, str) or not _STABLE.fullmatch(version):
            return False
        return self._save(self.enabled, version, self._last)

    def check(self, manual=False):
        if self._stopped or _offline():
            return False
        if self.busy:
            # A click during a scheduled check takes over that request. There
            # is no second HTTP call, but the user still gets explicit feedback.
            if manual and not self._manual:
                self._manual = True
                return True
            return False
        now = int(time.time())
        if not manual:
            if not self.enabled or (self._last and now - self._last < _DAY):
                return False
            # Reserve the daily attempt before contacting GitHub. A failed request
            # or repeated restarts while offline must not cause a retry loop.
            if not self._save(True, self._skipped, now):
                return False
        elif not self.preview:
            self._save(self.enabled, self._skipped, now)
        self._active = threading.Event()
        self._manual = bool(manual)
        self._timer.start(_TIMEOUT * 1000)
        worker = threading.Thread(
            target=_run_check, daemon=True, name="DrylessReleaseCheck",
            args=(weakref.ref(self), self._active, time.monotonic() + _TIMEOUT,
                  self._version, self._manual),
        )
        try:
            worker.start()
        except RuntimeError:
            self._completed.emit(self._active, UpdateResult("error", self._manual))
        return True

    def _timeout(self):
        if self.busy:
            self._finish(self._active, UpdateResult("error", self._manual))

    @pyqtSlot(object, object)
    def _finish(self, token, result):
        if token is not self._active:
            return
        if self._manual and not result.manual:
            result = UpdateResult(result.status, True, result.version, result.url)
        self._cancel()
        if result.manual or (self.enabled and result.status == "available" and result.version != self._skipped):
            self.finished.emit(result)
        elif self.enabled and result.status != "error":
            # A valid reply can supersede an older badge even without a new offer.
            self.clearAvailable.emit()

    def network_policy_changed(self):
        if _offline():
            self._cancel()
            self.clearAvailable.emit()

    def _cancel(self):
        self._timer.stop()
        if self._active is not None:
            self._active.set()
            self._active = None

    def shutdown(self):
        self._stopped = True
        self._cancel()
