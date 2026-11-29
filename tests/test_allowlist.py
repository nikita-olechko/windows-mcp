import json
from types import SimpleNamespace

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from windows_mcp.allowlist import config, targets
from windows_mcp.allowlist.gate import AppAllowlistGate
from windows_mcp.tools import register_all

ALLOWED_HWND = 100
OTHER_HWND = 200
TWS = config.parse("tws.exe=Trader Workstation")


@pytest.fixture
def fake_windows(monkeypatch):
    """Points with x < 500 are over TWS, the rest over Notepad; TWS has focus."""
    from windows_mcp.allowlist import windows

    owners = {ALLOWED_HWND: "tws.exe", OTHER_HWND: "notepad.exe"}
    state = {"focus": ALLOWED_HWND, "cursor": (10, 10)}
    monkeypatch.setattr(windows, "window_at", lambda x, y: ALLOWED_HWND if x < 500 else OTHER_HWND)
    monkeypatch.setattr(windows, "foreground_window", lambda: state["focus"])
    monkeypatch.setattr(windows, "cursor_position", lambda: state["cursor"])
    monkeypatch.setattr(windows, "root_window", lambda hwnd: hwnd)
    monkeypatch.setattr(windows, "process_name", lambda hwnd: owners.get(hwnd))
    return state


def _desktop(labels=None, windows_by_name=None):
    labels = labels or {}
    windows_by_name = windows_by_name or {}

    def find(name, refresh_state=True):
        window = windows_by_name.get(name)
        return (window, None) if window else (None, f"{name} not found")

    return SimpleNamespace(
        desktop_state=object(),
        get_coordinates_from_label=lambda label: labels[label],
        _find_window_by_name=find,
    )


def _check(name, args, desktop=None):
    AppAllowlistGate(TWS, get_desktop=lambda: desktop)._check(name, args)


def _refused(name, args, desktop=None) -> dict:
    with pytest.raises(ToolError) as exc:
        _check(name, args, desktop)
    return json.loads(str(exc.value))


def test_parse_entries_and_launch_names():
    allowlist = config.parse(" tws.exe=Trader Workstation|TWS , ibgateway.exe ")
    assert allowlist.allows_process("TWS.EXE")
    assert allowlist.allows_process("ibgateway.exe")
    assert not allowlist.allows_process("notepad.exe")
    assert allowlist.allows_launch_name("trader workstation")
    assert allowlist.allows_launch_name("TWS")
    assert not allowlist.allows_launch_name("Notepad")


def test_unset_variable_means_no_restriction(monkeypatch):
    monkeypatch.delenv(config.ENV_VAR, raising=False)
    assert config.load() is None
    monkeypatch.setenv(config.ENV_VAR, "  ")
    assert config.load() is None


def test_empty_process_rejected():
    with pytest.raises(ValueError):
        config.parse("=Trader Workstation")


def test_click_inside_allowed_window(fake_windows):
    _check("Click", {"loc": [100, 100]})
    _check("Click", {"loc": "[100, 100]"})


def test_click_outside_allowed_window(fake_windows):
    error = _refused("Click", {"loc": [900, 100]})
    assert error["code"] == "APP_NOT_ALLOWED"
    assert "notepad.exe" in error["reason"]


def test_label_resolves_to_its_window(fake_windows):
    desktop = _desktop(labels={1: (100, 5), 2: (900, 5)})
    _check("Click", {"label": 1}, desktop)
    _refused("Click", {"label": 2}, desktop)


def test_labels_require_snapshot(fake_windows):
    _refused("Click", {"label": 1}, SimpleNamespace(desktop_state=None))


def test_click_without_loc_uses_cursor(fake_windows):
    _check("Click", {})
    fake_windows["cursor"] = (900, 10)
    _refused("Click", {})


def test_drag_checks_both_ends(fake_windows):
    _check("Move", {"loc": [100, 1], "from_loc": [200, 1], "drag": True})
    _refused("Move", {"loc": [100, 1], "from_loc": [900, 1], "drag": True})


def test_type_and_shortcut_follow_focus(fake_windows):
    _check("Type", {"text": "x"})
    _check("Shortcut", {"shortcut": "ctrl+c"})
    fake_windows["focus"] = OTHER_HWND
    _refused("Type", {"text": "x"})
    _refused("Shortcut", {"shortcut": "ctrl+c"})


def test_multi_tools_check_every_point(fake_windows):
    _check("MultiSelect", {"locs": [[1, 1], [2, 2]]})
    _refused("MultiSelect", {"locs": [[1, 1], [900, 2]]})
    _check("MultiEdit", {"locs": [[1, 1, "a"]]})
    _refused("MultiEdit", {"locs": [[1, 1, "a"], [900, 1, "b"]]})
    _refused("MultiEdit", {"labels": [[7, "a"]]}, _desktop(labels={7: (900, 1)}))


def test_app_launch_by_allowed_name(fake_windows):
    _check("App", {"mode": "launch", "name": "Trader Workstation"})
    _refused("App", {"mode": "launch", "name": "Notepad"})
    _refused("App", {"name": "Notepad"})


def test_app_launch_executable(fake_windows):
    _check("App", {"mode": "launch_executable", "executable": r"C:\Jts\1050\tws.exe"})
    _refused("App", {"mode": "launch_executable", "executable": r"C:\Windows\notepad.exe"})


def test_app_switch_resolves_window(fake_windows):
    desktop = _desktop(
        windows_by_name={
            "Interactive Brokers": SimpleNamespace(name="TWS", handle=ALLOWED_HWND),
            "Notepad": SimpleNamespace(name="Notepad", handle=OTHER_HWND),
        }
    )
    _check("App", {"mode": "switch", "name": "Interactive Brokers"}, desktop)
    _refused("App", {"mode": "switch", "name": "Notepad"}, desktop)
    _refused("App", {"mode": "switch", "name": "Missing"}, desktop)


def test_read_only_tools_pass(fake_windows):
    fake_windows["focus"] = OTHER_HWND
    for name in ("Screenshot", "Snapshot", "Wait", "ControlStatus", "DisplayInventory"):
        _check(name, {})
    _check("Process", {"mode": "list"})


def test_powershell_and_kill_refused(fake_windows):
    _refused("PowerShell", {"command": "notepad"})
    _refused("Process", {"mode": "kill", "name": "notepad.exe"})


@pytest.mark.asyncio
async def test_every_registered_tool_is_classified(fake_windows):
    mcp = FastMCP("allowlist-coverage")
    register_all(mcp, get_desktop=lambda: None, get_analytics=lambda: None)
    async with Client(mcp) as client:
        tools = await client.list_tools()
    for tool in tools:
        try:
            targets.resolve(tool.name, {"mode": "list"}, None)
        except targets.Refused as exc:
            assert "not classified" not in str(exc), tool.name
        except KeyError, TypeError, ValueError:
            pass  # Classified but needs real arguments.
