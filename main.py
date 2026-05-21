"""
End-to-end demo wiring together: Harness + MCP + Skills + Subagent Spawner.

Companion code for:
  https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness
"""

from __future__ import annotations

import asyncio
import logging

from harness_runtime import Harness, HybridMemory, Sandbox
from mcp_client import MCPClient, MCPServer
from skill_registry import SkillRegistry
from subagent_spawner import SubagentSpawner, SubagentSpec
from wire_mcp import wire_mcp


class FakeModel:
    """Stand-in model — in production this is Claude / GPT / Llama via API."""
    async def complete(self, messages, tools):
        # In a real run, the model picks a tool from `tools`, or returns final.
        return {"type": "final", "content": "demo: configure a real ModelClient"}


async def main() -> None:
    logging.basicConfig(level=logging.INFO)

    skills = SkillRegistry("./skills")
    mcp = MCPClient([
        MCPServer(name="internal-crm", url="https://mcp.internal/crm"),
        MCPServer(name="code-executor", url="https://mcp.internal/sandbox"),
    ])
    spawner = SubagentSpawner()

    harness = Harness(
        model=FakeModel(),
        memory=HybridMemory(max_working_tokens=8000),
        sandbox=Sandbox(timeout_s=20.0),
    )

    # Wire MCP — every tool from every server is now sandbox-protected.
    try:
        await wire_mcp(harness, mcp)
    except Exception as e:
        logging.warning("MCP discovery failed (offline?): %s", e)

    # Optional: register a "spawn_subagent" tool that the model can call.
    async def _spawn(args):
        return await spawner.run_task(
            SubagentSpec(role=args.get("role", "generic")),
            goal=args["goal"],
        )

    harness.register_tool(
        "spawn_subagent",
        _spawn,
        {
            "name": "spawn_subagent",
            "description": "Spawn an isolated subagent for a focused subtask.",
            "parameters": {
                "type": "object",
                "properties": {
                    "role": {"type": "string"},
                    "goal": {"type": "string"},
                },
                "required": ["goal"],
            },
        },
    )

    # Inject any matching skills BEFORE the run starts.
    goal = "Audit the latest production deploy for regressions."
    for s in skills.find(goal):
        harness.memory.append({"role": "system",
                               "content": f"[skill:{s.name}] {s.instructions}"})

    answer = await harness.run(goal)
    print("ANSWER:", answer)

    await mcp.aclose()


if __name__ == "__main__":
    asyncio.run(main())
