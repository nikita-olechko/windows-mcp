"""Resolve which windows a tool call would act on, before it runs."""

import json
import ntpath
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from windows_mcp.allowlist import windows

# Tools that never act on a window's contents.
UNRESTRICTED = frozenset(
    {
        "Screenshot",
        "Snapshot",
        "DisplayInventory",
        "Wait",
        "WaitFor",
        "ControlStatus",
        "Notification",
        "Scrape",
        "FileSystem",
        "Registry",
    }
)
# Tools that can drive any application, so they are refused while an allowlist is active.
REFUSED = frozenset({"PowerShell"})


@dataclass(frozen=True)
class Target:
    """A window a call would act on, and why."""

    reason: str
    hwnd: int | None


@dataclass(frozen=True)
class LaunchTarget:
    """A launch request, judged by name rather than by window."""

    kind: str
    name: str | None


class Refused(Exception):
    """The call is not allowed regardless of target windows."""


def _parse(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _point(value: Any) -> tuple[int, int] | None:
    value = _parse(value)
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return int(value[0]), int(value[1])
    return None


def _at(reason: str, point: tuple[int, int]) -> Target:
    return Target(f"{reason} at ({point[0]},{point[1]})", windows.window_at(*point))


def _label_point(desktop: Any, label: Any) -> tuple[int, int]:
    if desktop is None or getattr(desktop, "desktop_state", None) is None:
        raise Refused("Call Snapshot before using element labels.")
    return tuple(desktop.get_coordinates_from_label(int(label)))


def _pointed(args: dict, desktop: Any, reason: str, fallback: Callable[[], Target]) -> list[Target]:
    point = _point(args.get("loc"))
    if point is None and args.get("label") is not None:
        point = _label_point(desktop, args["label"])
    targets = [_at(reason, point) if point else fallback()]
    start = _point(args.get("from_loc"))
    if start:
        targets.append(_at(f"{reason} start", start))
    return targets


def _focused() -> Target:
    return Target("focused window", windows.foreground_window())


def _under_cursor() -> Target:
    return _at("cursor", windows.cursor_position())


def _multi(args: dict, desktop: Any) -> list[Target]:
    targets = [_at("element", p) for p in map(_point, _parse(args.get("locs")) or []) if p]
    for item in _parse(args.get("labels")) or []:
        label = item[0] if isinstance(item, (list, tuple)) else item
        targets.append(_at("element", _label_point(desktop, label)))
    return targets


def _app(args: dict, desktop: Any) -> list[Target | LaunchTarget]:
    mode = args.get("mode") or "launch"
    if mode == "launch":
        return [LaunchTarget("launch", args.get("name"))]
    if mode == "launch_executable":
        executable = args.get("executable")
        return [LaunchTarget("executable", ntpath.basename(executable) if executable else None)]
    name = args.get("name")
    if not name:
        return [_focused()]
    if desktop is None:
        raise Refused("Desktop is not ready.")
    window, error = desktop._find_window_by_name(name, refresh_state=True)
    if window is None:
        raise Refused(error or f"No window matches {name!r}.")
    return [Target(f"window {window.name!r}", windows.root_window(window.handle))]


def resolve(name: str, args: dict | None, desktop: Any) -> list[Target | LaunchTarget] | None:
    """Targets for a call, or None when the tool does not act on a window."""
    args = args or {}
    if name in UNRESTRICTED:
        return None
    if name in REFUSED:
        raise Refused(f"{name} is disabled while an application allowlist is active.")
    match name:
        case "Click" | "Move":
            return _pointed(args, desktop, name.lower(), _under_cursor)
        case "Scroll":
            return _pointed(args, desktop, "scroll", _under_cursor)
        case "Type":
            return _pointed(args, desktop, "typing", _focused)
        case "Shortcut":
            return [_focused()]
        case "MultiSelect" | "MultiEdit":
            return _multi(args, desktop)
        case "App":
            return _app(args, desktop)
        case "Clipboard":
            return None
        case "Process":
            if (args.get("mode") or "list") == "list":
                return None
            raise Refused("Process kill is disabled while an application allowlist is active.")
    raise Refused(f"{name} is not classified for the application allowlist.")
