# The Death of Frameworks, The Rise of the Harness

Companion code for the article:
**[The Death of Frameworks, The Rise of the Harness — Why Software Architecture is Moving to Upstream Agentic Runtimes](https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness)**

This repository contains a minimal, runnable Python implementation of an **Agentic Runtime** ("Harness") — the architectural shift that's replacing agent frameworks like LangGraph and CrewAI.

The pattern in one line:

```text
Agent = Model + Harness
```

The model is swappable. The harness owns the event loop, the memory hierarchy, the sandbox, the MCP client, and the skill registry — so your application code is just *configuration*.

---

## What's in here

| File | Purpose |
| --- | --- |
| `harness_runtime.py` | The Harness itself — event loop, hybrid memory, sandbox, loop detection |
| `skill_registry.py` | File-backed self-generating skill store with confidence-weighted retrieval |
| `mcp_client.py` | Minimal MCP-style client: discover tools, call them, surface them to the harness |
| `wire_mcp.py` | Bridge that registers MCP tools as sandbox-protected harness tools |
| `subagent_spawner.py` | Runtime multi-agent — spawn isolated subagents in containers |
| `main.py` | End-to-end demo wiring all of the above together |
| `harness_config.yaml` | Declarative configuration — what your "agent application" actually looks like |

---

## Installation

```bash
python -m venv .venv
# Windows
.\.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### Requirements

- Python **3.11+** (uses modern type syntax — `list[...]`, `dict[...]`, `str | None`)
- For `subagent_spawner.py`: a working **Docker** installation (optional — only needed if you actually spawn subagents)
- For real model calls: a `ModelClient` implementation against your provider of choice (Anthropic, OpenAI, local Ollama, etc.). The demo ships with a `FakeModel` stub.

---

## Run the demo

```bash
python main.py
```

You will see the harness:

1. Initialize hybrid memory + sandbox.
2. Attempt MCP discovery (will warn if no MCP servers are reachable — that's fine for the demo).
3. Register a `spawn_subagent` tool.
4. Inject any matching skills from `./skills/`.
5. Run the event loop with the `FakeModel`.

To make it actually *do* something useful, replace `FakeModel` with a real `ModelClient` that calls your LLM provider and returns either:

```python
{"type": "final", "content": "..."}                     # terminal answer
{"name": "tool_name", "args": {...}}                    # tool call
```

That's the entire contract.

---

## Architecture in 30 seconds

```
            ┌────────────────────────────────────────┐
            │              Harness                   │
            │  ┌──────────────────────────────────┐  │
   user ───►│  │           Event Loop             │  │
            │  └──────────────────────────────────┘  │
            │   │            │             │         │
            │   ▼            ▼             ▼         │
            │ Memory      Sandbox      Skills/MCP    │
            │ (hybrid)   (timeouts,   (auto-disco,   │
            │            deny-list,    confidence-   │
            │            output cap)   ranked)       │
            └────────────────────────────────────────┘
                       ▲          ▲          ▲
                       │          │          │
                  Model API   Subagents   MCP Servers
                  (swappable) (containers) (your data)
```

Application code never touches the loop, the memory, or the sandbox — it talks to the runtime.

---

## License

MIT — use it, fork it, build a harness on top of it.

---

📖 **Read the full article:** [https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness](https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness)
