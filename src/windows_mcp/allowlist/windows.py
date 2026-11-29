"""Win32 lookups that map screen points and window handles to owning processes."""

import ctypes
from ctypes import wintypes

import psutil

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.WindowFromPoint.argtypes = [wintypes.POINT]
_user32.WindowFromPoint.restype = wintypes.HWND
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]

_GA_ROOTOWNER = 3


def root_window(hwnd: int | None) -> int | None:
    """Top-level owner of a window, so popups and dialogs map to their app."""
    if not hwnd:
        return None
    return _user32.GetAncestor(hwnd, _GA_ROOTOWNER) or hwnd


def window_at(x: int, y: int) -> int | None:
    """Top-level window under a screen point."""
    return root_window(_user32.WindowFromPoint(wintypes.POINT(int(x), int(y))))


def foreground_window() -> int | None:
    return root_window(_user32.GetForegroundWindow())


def cursor_position() -> tuple[int, int]:
    point = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def process_name(hwnd: int | None) -> str | None:
    """Executable name owning a window, or None if it cannot be determined."""
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    try:
        return psutil.Process(pid.value).name()
    except psutil.NoSuchProcess, psutil.AccessDenied:
        return None
