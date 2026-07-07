"""Config-driven MCP client for Code Scout.

Code Scout's agent loop (agent.py) is synchronous, but the MCP SDK is async-only.
Rather than spin up a fresh event loop per call (which would tear down each server
connection immediately after use), SyncMCPManager runs one persistent asyncio event
loop on a background thread for the lifetime of the process, and exposes plain sync
methods to the rest of the codebase.

No server (e.g. GitHub) is named anywhere in this file -- everything comes from
config.json, mirroring the mcpServers format used by Claude Desktop/Cursor.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading

from .safety import PROJECT_ROOT

CONFIG_PATH = os.path.join(PROJECT_ROOT, "config.json")


def load_mcp_config(path: str = CONFIG_PATH) -> dict:
    """Read config.json and substitute ${ENV_VAR} references from the environment.
    Returns {} if the file does not exist -- no config means zero MCP servers, not a crash.
    """
    if not os.path.exists(path):
        return {}

    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    def substitute(match: re.Match) -> str:
        var = match.group(1)
        value = os.environ.get(var)
        if value is None:
            raise RuntimeError(f"config.json references ${{{var}}}, but it isn't set in your .env")
        return value

    resolved = re.sub(r"\$\{([A-Z0-9_]+)\}", substitute, raw)
    try:
        data = json.loads(resolved)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"config.json is not valid JSON: {e}") from e
    return data.get("mcpServers", {})


class SyncMCPManager:
    """Sync-facing wrapper. All async MCP work happens on a dedicated background thread."""

    def __init__(self):
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self._stack = None  # AsyncExitStack, created inside the loop thread
        self.openai_tools: list[dict] = []   # merged tool schemas, namespaced "<server>.<tool>"
        self._tool_route: dict[str, tuple] = {}  # namespaced name -> (session, real_tool_name)
        self.connected_servers: set[str] = set()

    def _run(self, coro):
        """Submit a coroutine to the background loop and block for the result."""
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result()

    async def _connect_one(self, name: str, cfg: dict):
        from contextlib import AsyncExitStack
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        if self._stack is None:
            self._stack = AsyncExitStack()

        read, write, _ = await self._stack.enter_async_context(
            streamablehttp_client(cfg["url"], headers=cfg.get("headers"))
        )
        session = await self._stack.enter_async_context(ClientSession(read, write))
        await session.initialize()

        tools = await session.list_tools()
        added = 0
        for tool in tools.tools:
            namespaced = f"{name}.{tool.name}"
            self._tool_route[namespaced] = (session, tool.name)
            self.openai_tools.append({
                "type": "function",
                "function": {
                    "name": namespaced,
                    "description": f"[{name} MCP server] {tool.description or ''}",
                    "parameters": tool.inputSchema,
                },
            })
            added += 1
        self.connected_servers.add(name)
        return added

    def connect_all(self, servers: dict) -> dict:
        """servers: output of load_mcp_config(). Returns {server_name: tools_added_or_error}."""
        import traceback
        results = {}
        for name, cfg in servers.items():
            try:
                results[name] = self._run(self._connect_one(name, cfg))
            except Exception as e:  # noqa: BLE001 - report per-server, don't kill the agent startup
                detail = "".join(traceback.format_exception(type(e), e, e.__traceback__))
                results[name] = f"error: {type(e).__name__}: {e}\n{detail}"
        return results

    def call_tool(self, namespaced_name: str, args: dict) -> dict:
        route = self._tool_route.get(namespaced_name)
        if route is None:
            return {"error": f"unknown MCP tool: {namespaced_name}"}
        session, real_name = route

        async def _call():
            result = await session.call_tool(real_name, args)
            text = result.content[0].text if result.content else ""
            return text

        try:
            text = self._run(_call())
        except Exception as e:  # noqa: BLE001
            return {"error": f"MCP tool {namespaced_name} failed: {e}"}
        return {"content": text}

    def status(self) -> dict:
        return {
            "connected_servers": sorted(self.connected_servers),
            "tool_count": len(self.openai_tools),
            "tools": sorted(self._tool_route.keys()),
        }

    def close(self) -> None:
        if self._stack is not None:
            try:
                self._run(self._stack.aclose())
            except Exception:
                pass
        self._loop.call_soon_threadsafe(self._loop.stop)