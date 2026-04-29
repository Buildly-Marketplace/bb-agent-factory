from __future__ import annotations

from pathlib import Path


class MemoryService:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or Path("data/memory")
        self.root.mkdir(parents=True, exist_ok=True)

    def write_agent_memory(self, agent_slug: str, content: str) -> Path:
        path = self.root / f"{agent_slug}.md"
        path.write_text(content)
        return path

    def read_agent_memory(self, agent_slug: str) -> str:
        path = self.root / f"{agent_slug}.md"
        return path.read_text() if path.exists() else ""
