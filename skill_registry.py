"""
A persistent skill registry. Skills are reusable, abstract capabilities the
agent has learned. They are NOT prompts — they are structured artifacts the
harness retrieves on demand and injects only when relevant.

Companion code for:
  https://www.onemancrew.dev/blog/death-of-frameworks-rise-of-the-harness
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Skill:
    name: str
    description: str           # used for retrieval — short, intent-focused
    triggers: list[str]        # keywords / task patterns that activate this skill
    instructions: str          # how to perform the task
    code: str | None = None    # optional executable companion (validated before use)
    success_count: int = 0
    failure_count: int = 0
    created_at: float = field(default_factory=time.time)

    @property
    def confidence(self) -> float:
        total = self.success_count + self.failure_count
        return self.success_count / total if total else 0.5

    def fingerprint(self) -> str:
        return hashlib.sha256(
            (self.name + self.instructions + (self.code or "")).encode()
        ).hexdigest()[:12]


class SkillRegistry:
    """File-backed registry: one JSON file per skill, retrieval by trigger match."""

    def __init__(self, root: str | Path = "./skills") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    # --- persistence -------------------------------------------------------

    def save(self, skill: Skill) -> Path:
        path = self.root / f"{skill.name}.json"
        path.write_text(json.dumps(asdict(skill), indent=2), encoding="utf-8")
        return path

    def all(self) -> list[Skill]:
        skills: list[Skill] = []
        for p in self.root.glob("*.json"):
            data = json.loads(p.read_text(encoding="utf-8"))
            skills.append(Skill(**data))
        return skills

    # --- retrieval ---------------------------------------------------------

    def find(self, query: str, top_k: int = 3, min_confidence: float = 0.4) -> list[Skill]:
        q = query.lower()
        scored: list[tuple[float, Skill]] = []
        for s in self.all():
            if s.confidence < min_confidence:
                continue
            score = sum(1 for t in s.triggers if t.lower() in q)
            if score:
                scored.append((score + s.confidence, s))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [s for _, s in scored[:top_k]]

    # --- learning loop -----------------------------------------------------

    def record_outcome(self, name: str, success: bool) -> None:
        path = self.root / f"{name}.json"
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        if success:
            data["success_count"] += 1
        else:
            data["failure_count"] += 1
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def promote(self, skill: Skill) -> Skill:
        """Called by the harness after a successful novel task: stores the
        distilled skill so the next agent run starts smarter."""
        existing = {s.name for s in self.all()}
        if skill.name in existing:
            self.record_outcome(skill.name, success=True)
            return skill
        self.save(skill)
        return skill
