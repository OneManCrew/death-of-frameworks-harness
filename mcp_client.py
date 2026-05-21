"""
A minimal MCP-style client. In production you would use an official MCP SDK,
but the contract is small enough to illustrate from scratch:

    GET  /mcp/tools         -> list of tool schemas
    POST /mcp/call          -> { name, args } -> { result | error }

The harness registers EVERY discovered tool through its sandbox, so MCP servers
get the same loop/timeout/output-cap protections as in-process tools.

Companion code for:
  https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class MCPServer:
    name: str
    url: str
    auth_header: str | None = None  # e.g. "Bearer …" — usually delegated by harness


class MCPClient:
    def __init__(self, servers: list[MCPServer], timeout_s: float = 15.0) -> None:
        self.servers = servers
        self._client = httpx.AsyncClient(timeout=timeout_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    def _headers(self, srv: MCPServer) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if srv.auth_header:
            h["Authorization"] = srv.auth_header
        return h

    # --- discovery ---------------------------------------------------------

    async def discover(self) -> list[dict[str, Any]]:
        """Returns a flat list of tool schemas, namespaced by server name so
        two servers can expose tools with the same local name without conflict."""
        async def _one(srv: MCPServer) -> list[dict[str, Any]]:
            r = await self._client.get(f"{srv.url}/mcp/tools",
                                       headers=self._headers(srv))
            r.raise_for_status()
            tools = r.json().get("tools", [])
            for t in tools:
                t["name"] = f"{srv.name}.{t['name']}"
                t["__server__"] = srv.name
            return tools

        results = await asyncio.gather(*[_one(s) for s in self.servers],
                                       return_exceptions=True)
        flat: list[dict[str, Any]] = []
        for r in results:
            if isinstance(r, Exception):
                continue
            flat.extend(r)
        return flat

    # --- invocation --------------------------------------------------------

    async def call(self, namespaced_name: str, args: dict[str, Any]) -> Any:
        server_name, _, local = namespaced_name.partition(".")
        srv = next((s for s in self.servers if s.name == server_name), None)
        if srv is None:
            raise ValueError(f"unknown MCP server '{server_name}'")
        r = await self._client.post(
            f"{srv.url}/mcp/call",
            headers=self._headers(srv),
            json={"name": local, "args": args},
        )
        r.raise_for_status()
        payload = r.json()
        if "error" in payload:
            raise RuntimeError(payload["error"])
        return payload.get("result")
