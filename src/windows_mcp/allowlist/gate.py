"""Middleware that refuses tool calls aimed at windows outside the allowlist."""

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext

from windows_mcp.allowlist import targets, windows
from windows_mcp.allowlist.config import Allowlist

logger = logging.getLogger(__name__)


class AppAllowlistGate(Middleware):
    """Check every window a call would touch before the call takes desktop control."""

    def __init__(self, allowlist: Allowlist, get_desktop: Callable[[], Any]) -> None:
        self.allowlist = allowlist
        self.get_desktop = get_desktop

    def _refuse(self, reason: str) -> ToolError:
        return ToolError(
            json.dumps(
                {
                    "code": "APP_NOT_ALLOWED",
                    "reason": reason,
                    "allowed": self.allowlist.describe(),
                    "configure": (
                        "Only the user can change this: WINDOWS_MCP_ALLOWED_APPS in the env of this "
                        "server's entry in the MCP client config (for Claude Code, mcpServers in "
                        "~/.claude.json), then reconnect the server. ~/.windows-mcp/config.toml does "
                        "not hold the allowlist."
                    ),
                },
                ensure_ascii=False,
            )
        )

    def _check(self, name: str, args: dict | None) -> None:
        try:
            desktop = self.get_desktop()
        except Exception:
            desktop = None
        try:
            resolved = targets.resolve(name, args, desktop)
        except targets.Refused as exc:
            raise self._refuse(str(exc)) from exc
        for target in resolved or []:
            if isinstance(target, targets.LaunchTarget):
                allowed = (
                    self.allowlist.allows_launch_name(target.name)
                    if target.kind == "launch"
                    else self.allowlist.allows_process(target.name)
                )
                if not allowed:
                    raise self._refuse(f"Launching {target.name!r} is not allowed.")
                continue
            process = windows.process_name(target.hwnd)
            if not self.allowlist.allows_process(process):
                raise self._refuse(f"{target.reason} belongs to {process or 'no application'}.")

    async def on_call_tool(self, context: MiddlewareContext, call_next: Callable) -> Any:
        name = context.message.name
        args = getattr(context.message, "arguments", None)
        await asyncio.to_thread(self._check, name, args)
        return await call_next(context)
