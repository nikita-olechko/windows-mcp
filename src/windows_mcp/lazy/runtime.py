"""Desktop runtime that starts on the first tool call instead of at server start."""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

ENV_VAR = "WINDOWS_MCP_LAZY_START"
_TRUE = {"1", "true", "yes", "on", "enabled"}


def enabled() -> bool:
    """Whether WINDOWS_MCP_LAZY_START asks for a deferred runtime."""
    return os.getenv(ENV_VAR, "").strip().lower() in _TRUE


class LazyRuntime:
    """Runs *start* once, on demand, and *stop* at shutdown if it ran.

    *start* cleans up after its own failures; a failed start is retried on the next call.
    """

    def __init__(
        self,
        start: Callable[[], Awaitable[None]],
        stop: Callable[[], Awaitable[None]],
    ) -> None:
        self._start = start
        self._stop = stop
        self._lock = asyncio.Lock()
        self.started = False

    async def ensure_started(self) -> None:
        if self.started:
            return
        async with self._lock:
            if self.started:
                return
            logger.info("Starting desktop runtime on first tool call")
            await self._start()
            self.started = True

    async def shutdown(self) -> None:
        async with self._lock:
            if not self.started:
                return
            self.started = False
            await self._stop()
