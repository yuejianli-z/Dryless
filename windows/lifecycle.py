"""Windows session notifications and activation of an existing instance."""
import ctypes as ct
from ctypes import wintypes
import sys


class SingleInstance:
    """An auto-reset event atomically claims this desktop session.

    A manual launch can signal the first process even while its UI is loading.
    Windows releases the event when the last process closes its handle.
    """
    def __init__(self, login, name=r"Local\Dryless.Desktop.58ca3381"):
        self.primary = True
        self.handle = self.notifier = None
        if sys.platform != "win32":
            return
        api = self.api = ct.WinDLL("kernel32", use_last_error=True)
        api.CreateEventW.restype = wintypes.HANDLE
        api.CreateEventW.argtypes = (ct.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
        api.SetEvent.argtypes = api.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.handle = api.CreateEventW(None, False, False, name)
        error = ct.get_last_error()
        if not self.handle:
            raise ct.WinError(error)
        if error == 183:  # ERROR_ALREADY_EXISTS
            self.primary = False
            if not login:
                api.SetEvent(self.handle)
            self.close()

    def listen(self, window, callback):
        if self.handle:
            from PyQt6.QtCore import QWinEventNotifier
            self.notifier = QWinEventNotifier(self.handle, window)
            self.notifier.activated.connect(lambda *_: callback())

    def close(self):
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier = None
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def register_session(window):
    """Create a native window even when starting hidden so it receives broadcasts."""
    if sys.platform != "win32":
        return
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    hwnd = wintypes.HWND(int(window.winId()))
    wts = ct.windll.wtsapi32
    if not wts.WTSRegisterSessionNotification(hwnd, 0):  # NOTIFY_FOR_THIS_SESSION
        # The service may still be coming up during login.
        window.session_changed("lock", not session_available())
        QTimer.singleShot(2000, lambda: None if window._closing else register_session(window))
        return
    QApplication.instance().aboutToQuit.connect(lambda: wts.WTSUnRegisterSessionNotification(hwnd))
    window.session_changed("lock", not session_available())


def session_available():
    # WTSINFOEXW level 1 begins with an 8-byte aligned union on Windows x64.
    # Only inspect the connection state and lock flags.
    data, size = ct.c_void_p(), wintypes.DWORD()
    api = ct.windll.wtsapi32
    if not api.WTSQuerySessionInformationW(None, -1, 25, ct.byref(data), ct.byref(size)):
        # Some restricted tokens cannot query Terminal Services. Check access
        # to the input desktop without switching desktops or asking for rights.
        user = ct.windll.user32
        user.OpenInputDesktop.restype = wintypes.HANDLE
        desktop = user.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS
        if desktop:
            user.CloseDesktop(wintypes.HANDLE(desktop))
        return bool(desktop)
    try:
        if size.value < 20:
            return False
        level, _, _, state, flags = (wintypes.DWORD * 5).from_address(data.value)
        return level == 1 and state == 0 and flags == 1  # WTSActive and unlocked
    finally:
        api.WTSFreeMemory(data)


def handle_message(window, message):
    msg = wintypes.MSG.from_address(int(message))
    if msg.message == 0x02B1:  # WM_WTSSESSION_CHANGE
        if msg.wParam == 7:
            window.session_changed("lock", True)
        elif msg.wParam == 8:
            window.session_changed("lock", False)
        elif msg.wParam in (2, 4):  # console / remote disconnect
            window.session_changed("disconnected", True)
        elif msg.wParam in (1, 3):  # console / remote connect
            if session_available() is False:
                window.session_changed("lock", True)
            window.session_changed("disconnected", False)
    elif msg.message == 0x0218:  # WM_POWERBROADCAST
        if msg.wParam == 4:  # PBT_APMSUSPEND
            window.session_changed("sleep", True)
        elif msg.wParam in (6, 7):  # user-initiated resume, never an unattended wake
            if session_available() is False:
                window.session_changed("lock", True)
            window.session_changed("sleep", False)
