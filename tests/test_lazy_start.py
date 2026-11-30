import asyncio

import pytest
from fastmcp import Client, FastMCP

from windows_mcp.lazy import runtime as lazy_runtime
from windows_mcp.lazy.gate import LazyStartGate
from windows_mcp.lazy.runtime import LazyRuntime


class Calls:
    def __init__(self, fail_starts: int = 0) -> None:
        self.starts = 0
        self.stops = 0
        self.fail_starts = fail_starts

    async def start(self) -> None:
        self.starts += 1
        await asyncio.sleep(0.01)
        if self.starts <= self.fail_starts:
            raise RuntimeError("start failed")

    async def stop(self) -> None:
        self.stops += 1


@pytest.mark.parametrize("value", ["1", "true", "YES", " on ", "enabled"])
def test_enabled_values(monkeypatch, value):
    monkeypatch.setenv(lazy_runtime.ENV_VAR, value)
    assert lazy_runtime.enabled()


@pytest.mark.parametrize("value", [None, "", "0", "false", "off"])
def test_disabled_values(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(lazy_runtime.ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(lazy_runtime.ENV_VAR, value)
    assert not lazy_runtime.enabled()


@pytest.mark.asyncio
async def test_starts_once_under_concurrent_calls():
    calls = Calls()
    runtime = LazyRuntime(calls.start, calls.stop)
    await asyncio.gather(*(runtime.ensure_started() for _ in range(5)))
    assert calls.starts == 1
    assert runtime.started


@pytest.mark.asyncio
async def test_failed_start_is_retried():
    calls = Calls(fail_starts=1)
    runtime = LazyRuntime(calls.start, calls.stop)
    with pytest.raises(RuntimeError):
        await runtime.ensure_started()
    assert not runtime.started
    await runtime.ensure_started()
    assert calls.starts == 2
    assert runtime.started


@pytest.mark.asyncio
async def test_shutdown_only_stops_a_started_runtime():
    calls = Calls()
    runtime = LazyRuntime(calls.start, calls.stop)
    await runtime.shutdown()
    assert calls.stops == 0
    await runtime.ensure_started()
    await runtime.shutdown()
    await runtime.shutdown()
    assert calls.stops == 1


@pytest.mark.asyncio
async def test_gate_starts_runtime_on_first_tool_call_only():
    calls = Calls()
    runtime = LazyRuntime(calls.start, calls.stop)
    mcp = FastMCP("lazy")
    mcp.add_middleware(LazyStartGate(runtime))

    @mcp.tool(name="Ping")
    def ping() -> str:
        return "pong"

    async with Client(mcp) as client:
        await client.list_tools()
        assert calls.starts == 0
        await client.call_tool("Ping", {})
        await client.call_tool("Ping", {})
    assert calls.starts == 1
