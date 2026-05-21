"""
Runtime-level multi-agent: spawn a fresh harness in an isolated container,
talk to it via a clean API, then tear it down. No shared memory, no shared
context window, no leakage between primary and subagent.

Companion code for:
  https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness
"""

from __future__ import annotations

import asyncio
import json
import secrets
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class SubagentSpec:
    image: str = "ghcr.io/onemancrew/hermes-agent:latest"
    role: str = "generic"             # passed as env var; selects skill subset
    timeout_s: float = 120.0
    cpu: str = "1"
    memory_mb: int = 1024


class SubagentSpawner:
    """Thin wrapper over a container runtime. Replace the docker calls with
    the orchestrator of your choice — the contract is identical."""

    def __init__(self, network: str = "agent-net") -> None:
        self.network = network
        self._client = httpx.AsyncClient(timeout=30)

    async def _docker(self, *args: str) -> str:
        proc = await asyncio.create_subprocess_exec(
            "docker", *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"docker {args[0]} failed: {stderr.decode()}")
        return stdout.decode().strip()

    async def run_task(self, spec: SubagentSpec, goal: str,
                       inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        name = f"subagent-{secrets.token_hex(4)}"
        token = secrets.token_urlsafe(24)

        # 1) start the ephemeral harness
        await self._docker(
            "run", "-d", "--rm",
            "--name", name,
            "--network", self.network,
            "--cpus", spec.cpu,
            "--memory", f"{spec.memory_mb}m",
            "-e", f"AGENT_ROLE={spec.role}",
            "-e", f"AGENT_TOKEN={token}",
            spec.image,
        )

        try:
            # 2) wait for the harness to come up
            url = f"http://{name}:8080"
            for _ in range(30):
                try:
                    r = await self._client.get(f"{url}/health", timeout=2)
                    if r.status_code == 200:
                        break
                except httpx.HTTPError:
                    await asyncio.sleep(0.5)
            else:
                raise TimeoutError(f"subagent {name} never became ready")

            # 3) submit the task
            r = await self._client.post(
                f"{url}/run",
                headers={"Authorization": f"Bearer {token}"},
                content=json.dumps({"goal": goal, "inputs": inputs or {}}),
                timeout=spec.timeout_s,
            )
            r.raise_for_status()
            return r.json()
        finally:
            # 4) tear down — context, memory, sandbox, all gone
            await self._docker("rm", "-f", name)
