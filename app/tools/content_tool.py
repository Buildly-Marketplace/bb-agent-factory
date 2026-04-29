from __future__ import annotations

from pathlib import Path


class ContentTool:
    def save_draft(self, payload: dict[str, object]) -> dict[str, object]:
        drafts_dir = Path("data/agent_outputs/content_drafts")
        drafts_dir.mkdir(parents=True, exist_ok=True)
        title = str(payload.get("title", "untitled")).strip().lower().replace(" ", "-")[:80]
        if not title:
            title = "untitled"
        file_path = drafts_dir / f"{title}.md"
        content = str(payload.get("content", ""))
        file_path.write_text(content)
        return {
            "status": "draft_saved",
            "path": str(file_path),
            "title": str(payload.get("title", "Untitled")),
        }
