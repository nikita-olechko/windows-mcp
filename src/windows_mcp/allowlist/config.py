"""Allowed-application configuration read from WINDOWS_MCP_ALLOWED_APPS."""

import os
from dataclasses import dataclass, field

ENV_VAR = "WINDOWS_MCP_ALLOWED_APPS"


@dataclass(frozen=True)
class AllowedApp:
    """One controllable application.

    Attributes:
        process: Executable name of the app's windows, compared case-insensitively.
        launch_names: Start Menu names App(mode="launch") may open for this app.
    """

    process: str
    launch_names: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Allowlist:
    """Applications whose windows the input tools may act on."""

    apps: tuple[AllowedApp, ...]

    def allows_process(self, process: str | None) -> bool:
        if not process:
            return False
        name = process.casefold()
        return any(app.process.casefold() == name for app in self.apps)

    def allows_launch_name(self, name: str | None) -> bool:
        if not name:
            return False
        wanted = name.strip().casefold()
        return any(wanted == launch.casefold() for app in self.apps for launch in app.launch_names)

    def describe(self) -> str:
        return ", ".join(app.process for app in self.apps)


def parse(value: str) -> Allowlist:
    """Parse ``process[=Launch Name|Other Name], ...`` into an Allowlist.

    Example: ``tws.exe=Trader Workstation`` allows windows of tws.exe and lets
    App(mode="launch") open the Start Menu entry "Trader Workstation".
    """
    apps = []
    for entry in value.split(","):
        entry = entry.strip()
        if not entry:
            continue
        process, _, launches = entry.partition("=")
        process = process.strip()
        if not process:
            raise ValueError(f"{ENV_VAR}: empty process name in entry {entry!r}")
        names = tuple(n.strip() for n in launches.split("|") if n.strip())
        apps.append(AllowedApp(process=process, launch_names=names))
    return Allowlist(apps=tuple(apps))


def load() -> Allowlist | None:
    """Return the configured allowlist, or None when the variable is unset (no restriction)."""
    value = os.getenv(ENV_VAR)
    if value is None or not value.strip():
        return None
    return parse(value)
