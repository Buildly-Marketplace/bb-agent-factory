from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


class BBAgentManagerHandoffService:
    """Builds local handoff packets for bb-agent-manager to continue dev workflows."""

    def run(self, payload: dict[str, object]) -> dict[str, object]:
        source_run_id = str(payload.get("source_run_id", ""))
        source_output_id = payload.get("source_output_id")
        report_summary = payload.get("report_summary", {})
        report_payload = payload.get("report_payload", {})

        repo_targets = payload.get("repo_targets", [])
        if not isinstance(repo_targets, list):
            repo_targets = []

        handoff_packet = {
            "handoff_target": "bb-agent-manager",
            "handoff_type": "development_repo_followup",
            "created_at": datetime.utcnow().isoformat(),
            "source_run_id": source_run_id,
            "source_output_id": source_output_id,
            "repo_targets": [str(item).strip() for item in repo_targets if str(item).strip()],
            "report_summary": report_summary if isinstance(report_summary, dict) else {"summary": str(report_summary)},
            "report_payload": report_payload if isinstance(report_payload, dict) else {"value": str(report_payload)},
            "request": {
                "instructions": [
                    "Open each listed repository in bb-agent-manager.",
                    "Display proposed problems from the report context.",
                    "Display proposed fixes and implementation tasks.",
                    "Preserve approval-gated actions for commits/pushes or external publishing.",
                ]
            },
            "status": "handoff_packet_created",
        }

        packet_path, markdown_path = self._persist_packet(handoff_packet, source_run_id=source_run_id)
        handoff_packet["packet_path"] = str(packet_path)
        handoff_packet["markdown_path"] = str(markdown_path)
        return handoff_packet

    def _persist_packet(self, packet: dict[str, object], *, source_run_id: str) -> tuple[Path, Path]:
        handoff_dir = Path("data/agent_outputs/handoffs")
        handoff_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        suffix = source_run_id[:12] if source_run_id else "manual"

        packet_path = handoff_dir / f"bb-agent-manager-handoff-{suffix}-{stamp}.json"
        packet_path.write_text(json.dumps(packet, indent=2))

        md_lines = [
            "# bb-agent-manager Handoff",
            "",
            f"- Source run: {packet.get('source_run_id', '')}",
            f"- Source output: {packet.get('source_output_id', '')}",
            f"- Created at: {packet.get('created_at', '')}",
            "",
            "## Repository Targets",
        ]
        repos = packet.get("repo_targets", [])
        if isinstance(repos, list) and repos:
            md_lines.extend([f"- {repo}" for repo in repos])
        else:
            md_lines.append("- (none provided)")

        md_lines.extend(
            [
                "",
                "## Requested Actions",
                "- Open relevant repositories",
                "- Display proposed problems",
                "- Display proposed fixes",
                "- Keep external-change actions approval-gated",
                "",
                "## Payload",
                "```json",
                json.dumps(packet.get("report_payload", {}), indent=2),
                "```",
            ]
        )

        markdown_path = handoff_dir / f"bb-agent-manager-handoff-{suffix}-{stamp}.md"
        markdown_path.write_text("\n".join(md_lines))
        return packet_path, markdown_path
