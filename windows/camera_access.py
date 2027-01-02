"""Open only the chosen video index. No frames, device identifiers or paths are logged."""
import sys
import time
from uuid import UUID


FRAME_TIMEOUT = 3.0


class CameraUnavailable(Exception):
    """Stable codes are translated in the presentation layer, including after a language switch."""


def camera_interfaces():
    """A missing KS interface is only a hint. Virtual capture sources can still work."""
    if sys.platform != 'win32':
        return None
    import ctypes as c
    try:
        size_of = c.WinDLL("cfgmgr32").CM_Get_Device_Interface_List_SizeW
        size_of.argtypes = (c.POINTER(c.c_ulong), c.c_void_p, c.c_wchar_p, c.c_ulong)
        size_of.restype = c.c_ulong
        # KSCATEGORY_VIDEO_CAMERA and legacy KSCATEGORY_VIDEO, present only.
        for value in ('E5323777-F976-4F5B-9B55-B94699C46E44', '6994AD05-93EF-11D0-A3CC-00A0C9223196'):
            size = c.c_ulong()
            if size_of(c.byref(size), UUID(value).bytes_le, None, 0) != 0:
                return None
            if size.value > 1:
                return True
        return False
    except (AttributeError, OSError):
        return None


def access_denied():
    """Read only the app-class consent and machine policy, never other apps' usage logs."""
    if sys.platform != 'win32':
        return False
    import winreg
    machine, user = winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER
    store = r'SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam'
    for hive, path, key, blocked in (
        (machine, r'SOFTWARE\Policies\Microsoft\Camera', 'AllowCamera', 0),
        (machine, store, 'Value', 'Deny'),
        (user, store, 'Value', 'Deny'),
        (user, store + r'\NonPackaged', 'Value', 'Deny'),
    ):
        try:
            with winreg.OpenKey(hive, path) as handle:
                if winreg.QueryValueEx(handle, key)[0] == blocked:
                    return True
        except OSError:
            continue
    return False


def open_capture(cv, index, width, height, stopping, interfaces, *, read_frame=None):
    """Require a first BGR frame. Release each failed attempt before trying another backend."""
    # Keep Windows' normal preference. A driver can open via MSMF but never
    # supply a frame, in which case CAP_ANY alone does not reach DirectShow.
    backends = (cv.CAP_MSMF, cv.CAP_DSHOW) if sys.platform == 'win32' else (cv.CAP_ANY,)
    opened = False
    for backend in backends:
        if stopping.is_set():
            return None, None
        cap = None
        keep = False
        try:
            cap = cv.VideoCapture(index, backend)
            if not cap.isOpened():
                continue
            opened = True
            if stopping.is_set():
                return None, None
            cap.set(cv.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv.CAP_PROP_FRAME_HEIGHT, height)
            until = time.monotonic() + FRAME_TIMEOUT
            while not stopping.is_set():
                ok, frame = read_frame(cap, until, opening=True) if read_frame else cap.read()
                if ok and frame is not None and frame.size and frame.ndim == 3 and frame.shape[2] == 3:
                    if stopping.is_set():
                        return None, None
                    keep = True
                    return cap, frame
                if time.monotonic() >= until or stopping.wait(.03):
                    break
        except PermissionError:
            raise CameraUnavailable('camera:denied') from None
        except (cv.error, OSError) as exc:
            if 'access denied' in str(exc).lower() or getattr(exc, 'winerror', None) == 5:
                raise CameraUnavailable('camera:denied') from None
        finally:
            if cap is not None and not keep:
                cap.release()
    if stopping.is_set():
        return None, None
    if access_denied():
        raise CameraUnavailable('camera:denied')
    if opened:
        raise CameraUnavailable('camera:no-frame')
    raise CameraUnavailable('camera:missing' if interfaces is False else 'camera:open')
