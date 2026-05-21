"""
Bridge between the Harness and an MCPClient.

Companion code for:
  https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness
"""

from __future__ import annotations

from harness_runtime import Harness
from mcp_client import MCPClient


async def wire_mcp(harness: Harness, mcp: MCPClient) -> None:
    """Attach all MCP tools to the harness. The harness sandbox still applies."""
    schemas = await mcp.discover()
    for schema in schemas:
        name = schema["name"]

        async def _call(args, _name=name):
            return await mcp.call(_name, args)

        harness.register_tool(name, _call, schema)
