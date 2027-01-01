"""Opt-in login launch through a per-user Windows Startup shortcut."""
import ctypes as ct
import os
from pathlib import Path
import sys
from uuid import UUID, uuid4

from version import PREVIEW

LOGIN_ARGUMENT = "--autostart"
# Only the installed copy's dedicated file is owned by the MSI. Portable
# downloads may move or be removed independently of an installed copy.
INSTALLED_LINK = "Dryless.Login.58ca3381.lnk"
PORTABLE_LINK = "Dryless.Portable.Login.58ca3381.lnk"
_DESCRIPTION = "Dryless · Launch at sign-in"


def is_supported():
    if (sys.platform != "win32" or not getattr(sys, "frozen", False)
            or PREVIEW or os.environ.get("DRYLESS_DATA_DIR")):
        return False
    # A one-file PyInstaller build runs from _MEIPASS. Only register the
    # original launcher, never an extracted or temporary copy.
    exe = Path(sys.executable)
    temporary = (getattr(sys, "_MEIPASS", None), os.getenv("TEMP"), os.getenv("TMP"))
    if not exe.is_absolute() or exe.suffix.lower() != ".exe":
        return False
    # TEMP and the launcher may use different 8.3/long spellings. Keep the
    # original check too, so a junction leading out of TEMP cannot opt in.
    try:
        resolved = exe.resolve()
        return not any(exe.is_relative_to(root) or resolved.is_relative_to(Path(root).resolve())
                       for root in temporary if root)
    except OSError:
        return False


def _shortcut_path():
    folder = ct.create_unicode_buffer(260)
    # CSIDL_STARTUP, current user. Respect redirected Start Menu folders.
    if ct.windll.shell32.SHGetFolderPathW(None, 7, None, 0, folder) != 0 or not folder.value:
        raise OSError("Cannot locate the Windows Startup folder")
    installed = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Dryless" / "Dryless.exe"
    is_installed = Path(sys.executable).resolve() == installed.resolve()
    return Path(folder.value) / (INSTALLED_LINK if is_installed else PORTABLE_LINK)


def _shell_link(path, *, write=False):
    """Use IShellLinkW and IPersistFile directly. No shell, scripts or elevation."""
    ptr, string = ct.c_void_p, ct.c_wchar_p
    link, file = ptr(), ptr()
    ole = ct.windll.ole32

    def guid(value):
        return ct.create_string_buffer(UUID(value).bytes_le)

    def check(hr):
        if hr < 0:
            raise OSError(f"Windows Shell error 0x{hr & 0xffffffff:08x}")

    def call(obj, index, types=(), *args):
        table = ct.cast(obj, ct.POINTER(ct.POINTER(ptr))).contents
        method = ct.WINFUNCTYPE(ct.c_long, ptr, *types)(table[index])
        check(method(obj, *args))

    init = ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
    if init != -2147417850:  # RPC_E_CHANGED_MODE means COM was already initialized.
        check(init)
    try:
        check(ole.CoCreateInstance(guid("00021401-0000-0000-C000-000000000046"), None, 1,
                                   guid("000214F9-0000-0000-C000-000000000046"), ct.byref(link)))
        call(link, 0, (ptr, ptr), guid("0000010b-0000-0000-C000-000000000046"), ct.byref(file))
        if write:
            call(link, 20, (string,), sys.executable)  # SetPath, independently of arguments
            call(link, 11, (string,), LOGIN_ARGUMENT)
            call(link, 7, (string,), _DESCRIPTION)
            call(file, 6, (string, ct.c_int), str(path), 1)  # Save
            return
        call(file, 5, (string, ct.c_ulong), str(path), 0)  # Load read-only
        target, args, description = (ct.create_unicode_buffer(32768) for _ in range(3))
        call(link, 3, (ptr, ct.c_int, ptr, ct.c_ulong), target, len(target), None, 4)  # SLGP_RAWPATH
        call(link, 10, (ptr, ct.c_int), args, len(args))
        call(link, 6, (ptr, ct.c_int), description, len(description))
        if args.value != LOGIN_ARGUMENT or description.value != _DESCRIPTION or not target.value:
            raise OSError("Another shortcut already uses this name")
        return Path(target.value)
    finally:
        for interface in (file, link):
            if interface:
                call(interface, 2)  # Release
        if init >= 0:
            ole.CoUninitialize()


def _shortcut_paths():
    # Both builds share one login preference. Keep separate filenames so an
    # MSI uninstall cannot remove the user's portable login shortcut.
    current = _shortcut_path()
    other = PORTABLE_LINK if current.name == INSTALLED_LINK else INSTALLED_LINK
    return current, current.with_name(other)


def _owned_target(path):
    try:
        if not path.is_symlink() and path.is_file():
            return _shell_link(path)
    except OSError:
        pass  # Not a readable Dryless shortcut. Never remove or replace it.
    return None


def _targets_current_executable(path):
    # Windows Shell may return a long path for the same 8.3 executable path.
    target = _owned_target(path)
    return target is not None and target.samefile(sys.executable)


def is_enabled():
    if not is_supported():
        return False
    try:
        return any((target := _owned_target(path)) and target.is_file()
                   for path in _shortcut_paths())
    except (OSError, KeyError):
        return False


def set_enabled(enabled):
    """Enable this copy exclusively, or disable all verified Dryless links."""
    if not is_supported():
        return False
    try:
        path, other = _shortcut_paths()
        if not enabled:
            removed = False
            for candidate in (path, other):
                if _owned_target(candidate) is not None:
                    candidate.unlink(missing_ok=True)
                    removed = True
            return (removed or not path.exists()) and not is_enabled()
        exists = path.exists()
        if path.is_symlink() or (exists and _owned_target(path) is None):
            return False
        temp = path.with_name(f".{uuid4().hex}.lnk")
        try:
            _shell_link(temp, write=True)
            if not _targets_current_executable(temp):
                return False
            if exists:
                temp.replace(path)
            else:
                temp.rename(path)
            if _owned_target(other) is not None:
                try:
                    other.unlink(missing_ok=True)
                except OSError:
                    # Leave the previous target in effect if switching failed.
                    if not exists and _targets_current_executable(path):
                        path.unlink(missing_ok=True)
                    return False
        finally:
            temp.unlink(missing_ok=True)
        return _targets_current_executable(path) and is_enabled()
    except (OSError, KeyError):
        return False
