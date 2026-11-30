"""Middleware that starts the desktop runtime before the first tool runs."""

from collections.abc import Callable
from typing import Any

from fastmcp.server.middleware import Middleware, MiddlewareContext

from windows_mcp.lazy.runtime import LazyRuntime


class LazyStartGate(Middleware):
    """Start the runtime on demand; must be the outermost tool middleware."""

    def __init__(self, runtime: LazyRuntime) -> None:
        self.runtime = runtime

    async def on_call_tool(self, context: MiddlewareContext, call_next: Callable) -> Any:
        await self.runtime.ensure_started()
        return await call_next(context)
