from __future__ import annotations

from pathlib import Path


class FileScanTool:
    def run(self, payload: dict[str, object]) -> dict[str, object]:
        root = Path(str(payload.get("path", ".")))
        files = [path for path in root.rglob("*") if path.is_file()][:100]
        return {
            "path": str(root.resolve()),
            "file_count": len(files),
            "sample_files": [str(path.relative_to(root)) for path in files[:10]] if root.exists() else [],
            "status": "read_only_summary",
        }
