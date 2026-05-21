"""
A minimal Agentic Runtime ("Harness").

The harness owns the event loop, the memory hierarchy, the sandbox, and the
loop-detection heuristics. The model is treated as a swappable component.

Companion code for:
  https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

logger = logging.getLogger("harness")


# ---------------------------------------------------------------------------
# Model interface — swappable, NOT a framework dependency
# ---------------------------------------------------------------------------

class ModelClient(Protocol):
    """Anything that can take a list of messages + tool schemas and return
    a structured action. The harness does not care which provider it is."""

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> dict[str, Any]: ...


# ---------------------------------------------------------------------------
# Hybrid memory: working / episodic / semantic
# ---------------------------------------------------------------------------

@dataclass
class HybridMemory:
    working: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=40))
    episodic: list[dict[str, Any]] = field(default_factory=list)
    semantic: dict[str, str] = field(default_factory=dict)
    max_working_tokens: int = 8000

    def append(self, message: dict[str, Any]) -> None:
        self.working.append(message)
        self.episodic.append({"ts": time.time(), **message})

    def compact(self, summarizer: Callable[[list[dict[str, Any]]], str]) -> None:
        """Compaction policy: when working memory is too large, summarize the
        oldest half into a single semantic note and drop those raw turns."""
        size = sum(len(json.dumps(m)) for m in self.working)
        if size < self.max_working_tokens * 4:  # rough char->token ratio
            return
        half = len(self.working) // 2
        old = [self.working.popleft() for _ in range(half)]
        summary = summarizer(old)
        key = f"summary:{int(time.time())}"
        self.semantic[key] = summary
        self.working.appendleft({"role": "system", "content": f"[memory] {summary}"})
        logger.info("compacted %d turns into semantic note %s", half, key)

    def render(self) -> list[dict[str, Any]]:
        sem = [{"role": "system", "content": f"[fact] {v}"}
               for v in list(self.semantic.values())[-5:]]
        return sem + list(self.working)


# ---------------------------------------------------------------------------
# Sandbox: every tool call is wrapped in a controlled environment
# ---------------------------------------------------------------------------

ToolFn = Callable[[dict[str, Any]], Awaitable[Any]]


@dataclass
class Sandbox:
    timeout_s: float = 20.0
    max_output_chars: int = 16_000
    deny_list: tuple[str, ...] = ("subprocess.Popen", "os.system", "eval", "exec")

    async def run(self, tool: ToolFn, args: dict[str, Any]) -> Any:
        # 1) static argument inspection
        flat = json.dumps(args, default=str).lower()
        for bad in self.deny_list:
            if bad.lower() in flat:
                raise PermissionError(f"sandbox: blocked unsafe argument '{bad}'")

        # 2) bounded execution
        try:
            result = await asyncio.wait_for(tool(args), timeout=self.timeout_s)
        except asyncio.TimeoutError as e:
            raise TimeoutError(f"sandbox: tool exceeded {self.timeout_s}s") from e

        # 3) output truncation — protects context window
        s = json.dumps(result, default=str)
        if len(s) > self.max_output_chars:
            s = s[: self.max_output_chars] + "\n…[truncated]"
            return json.loads(s) if s.startswith("{") else s
        return result


# ---------------------------------------------------------------------------
# The Harness itself — the event loop owns everything
# ---------------------------------------------------------------------------

@dataclass
class Harness:
    model: ModelClient
    memory: HybridMemory = field(default_factory=HybridMemory)
    sandbox: Sandbox = field(default_factory=Sandbox)
    tools: dict[str, ToolFn] = field(default_factory=dict)
    schemas: list[dict[str, Any]] = field(default_factory=list)
    max_steps: int = 25
    loop_window: int = 4  # detect identical actions within last N steps

    def register_tool(self, name: str, fn: ToolFn, schema: dict[str, Any]) -> None:
        self.tools[name] = fn
        self.schemas.append(schema)

    def _summarize(self, msgs: list[dict[str, Any]]) -> str:
        # Real harnesses call the model here; we keep it deterministic.
        return f"Earlier the agent performed {len(msgs)} steps."

    def _detect_loop(self, recent: list[str]) -> bool:
        tail = recent[-self.loop_window:]
        return len(tail) == self.loop_window and len(set(tail)) == 1

    async def run(self, goal: str) -> str:
        self.memory.append({"role": "user", "content": goal})
        action_log: list[str] = []

        for step in range(self.max_steps):
            self.memory.compact(self._summarize)
            decision = await self.model.complete(
                messages=self.memory.render(),
                tools=self.schemas,
            )

            # Terminal: model returned a final answer
            if decision.get("type") == "final":
                self.memory.append({"role": "assistant", "content": decision["content"]})
                return decision["content"]

            # Tool call path
            name = decision["name"]
            args = decision.get("args", {})
            signature = f"{name}:{json.dumps(args, sort_keys=True, default=str)}"
            action_log.append(signature)

            if self._detect_loop(action_log):
                logger.warning("loop detected on %s — forcing reflection", name)
                self.memory.append({
                    "role": "system",
                    "content": "You repeated the same action. Reflect and choose differently.",
                })
                continue

            if name not in self.tools:
                self.memory.append({"role": "tool", "name": name,
                                    "content": f"unknown tool '{name}'"})
                continue

            try:
                result = await self.sandbox.run(self.tools[name], args)
                self.memory.append({"role": "tool", "name": name,
                                    "content": json.dumps(result, default=str)})
            except Exception as e:
                logger.exception("tool %s failed", name)
                self.memory.append({"role": "tool", "name": name,
                                    "content": f"ERROR: {type(e).__name__}: {e}"})

        return "step budget exhausted"
