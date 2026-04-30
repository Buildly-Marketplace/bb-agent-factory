from __future__ import annotations

import html
import json
from typing import Any


def _esc(value: Any) -> str:
    return html.escape(str(value))


def _paragraph(text: Any) -> str:
    safe_text = _esc(text)
    return f"<p>{safe_text.replace(chr(10), '<br>')}</p>"


def _render_value(value: Any) -> str:
    if isinstance(value, dict):
        parts = ["<dl class=\"report-dl\">"]
        for key, item in value.items():
            parts.append(f"<dt>{_esc(key)}</dt><dd>{_render_value(item)}</dd>")
        parts.append("</dl>")
        return "".join(parts)
    if isinstance(value, list):
        parts = ["<ul class=\"report-list\">"]
        for item in value:
            parts.append(f"<li>{_render_value(item)}</li>")
        parts.append("</ul>")
        return "".join(parts)
    return _esc(value)


def _section(title: str, body: str) -> str:
    return f"<section class=\"report-section\"><h3>{_esc(title)}</h3>{body}</section>"


def _list_section(title: str, items: list[str]) -> str:
    if not items:
        return ""
    body = "<ul class=\"report-list\">" + "".join(f"<li>{_esc(item)}</li>" for item in items) + "</ul>"
    return _section(title, body)


def _repo_audit_report(data: dict[str, Any]) -> str:
    parts: list[str] = []
    parts.append(_section("Summary", _paragraph(data.get("summary", "No summary provided."))))
    parts.append(_section("Repository", f"<p><strong>Path:</strong> {_esc(data.get('repo_path', 'unknown'))}</p>"))
    parts.append(_list_section("Security Findings", [str(i) for i in data.get("security_findings", [])]))
    parts.append(_list_section("Duplicate Code Findings", [str(i) for i in data.get("duplicate_code_findings", [])]))
    parts.append(_list_section("Inefficiency Findings", [str(i) for i in data.get("inefficiency_findings", [])]))
    parts.append(_list_section("Missing Test Findings", [str(i) for i in data.get("missing_test_findings", [])]))
    parts.append(_list_section("Recommended Refactor Path", [str(i) for i in data.get("recommended_refactor_path", [])]))

    issues = data.get("suggested_issues", [])
    if isinstance(issues, list) and issues:
        issue_cards = ["<div class=\"report-cards\">"]
        for issue in issues:
            if isinstance(issue, dict):
                labels = issue.get("labels") or []
                issue_cards.append(
                    "<article class=\"report-card\">"
                    f"<h4>{_esc(issue.get('title', 'Untitled issue'))}</h4>"
                    f"<p><strong>Repo:</strong> {_esc(issue.get('repo', 'unknown'))}</p>"
                    f"<p><strong>Priority:</strong> {_esc(issue.get('priority', 'medium'))}</p>"
                    f"<p><strong>Labels:</strong> {_esc(', '.join(str(label) for label in labels))}</p>"
                    f"{_paragraph(issue.get('description', ''))}"
                    "</article>"
                )
            else:
                issue_cards.append(f"<article class=\"report-card\">{_esc(issue)}</article>")
        issue_cards.append("</div>")
        parts.append(_section("Suggested Issues", "".join(issue_cards)))

    return "".join(part for part in parts if part)


def _lead_report(data: dict[str, Any]) -> str:
    return "".join(
        [
            _section(
                "Lead Snapshot",
                (
                    f"<p><strong>Name:</strong> {_esc(data.get('name', 'Unknown'))}</p>"
                    f"<p><strong>Company:</strong> {_esc(data.get('company', 'Unknown'))}</p>"
                    f"<p><strong>Role:</strong> {_esc(data.get('role', ''))}</p>"
                    f"<p><strong>Website:</strong> {_esc(data.get('website', ''))}</p>"
                    f"<p><strong>Contact URL:</strong> {_esc(data.get('contact_url', ''))}</p>"
                    f"<p><strong>Email:</strong> {_esc(data.get('email', ''))}</p>"
                ),
            ),
            _section("Reason This Fits", _paragraph(data.get("reason_fit", ""))),
            _section("Confidence", f"<p>{_esc(data.get('confidence_score', 0.0))}</p>"),
        ]
    )


def _email_report(data: dict[str, Any]) -> str:
    return "".join(
        [
            _section(
                "Recipient",
                (
                    f"<p><strong>Name:</strong> {_esc(data.get('recipient_name', ''))}</p>"
                    f"<p><strong>Email:</strong> {_esc(data.get('recipient_email', ''))}</p>"
                    f"<p><strong>Company:</strong> {_esc(data.get('company', ''))}</p>"
                ),
            ),
            _section("Subject", _paragraph(data.get("subject", ""))),
            _section("Email Body", f"<pre class=\"report-pre\">{_esc(data.get('body', ''))}</pre>"),
        ]
    )


def _ai_gap_report(data: dict[str, Any]) -> str:
    return "".join(
        [
            _section(
                "Query Result",
                (
                    f"<p><strong>Query:</strong> {_esc(data.get('query', ''))}</p>"
                    f"<p><strong>Gap Type:</strong> {_esc(data.get('gap_type', ''))}</p>"
                    f"<p><strong>Buildly Present:</strong> {_esc(data.get('buildly_present', False))}</p>"
                    f"<p><strong>Confidence:</strong> {_esc(data.get('confidence_score', 0.0))}</p>"
                ),
            ),
            _list_section("Competitors Found", [str(i) for i in data.get("competitors", [])]),
            _section("Opportunity", _paragraph(data.get("opportunity", ""))),
            _list_section("Recommended Content", [str(i) for i in data.get("recommended_content", [])]),
        ]
    )


def _content_report(data: dict[str, Any]) -> str:
    return "".join(
        [
            _section(
                "Content Metadata",
                (
                    f"<p><strong>Title:</strong> {_esc(data.get('title', ''))}</p>"
                    f"<p><strong>Type:</strong> {_esc(data.get('content_type', ''))}</p>"
                    f"<p><strong>Target Platform:</strong> {_esc(data.get('target_platform', ''))}</p>"
                    f"<p><strong>Target Query:</strong> {_esc(data.get('target_query', ''))}</p>"
                    f"<p><strong>Status:</strong> {_esc(data.get('status', ''))}</p>"
                ),
            ),
            _section("Draft Content", f"<pre class=\"report-pre\">{_esc(data.get('content', ''))}</pre>"),
        ]
    )


def _deep_repo_audit_report(data: dict[str, Any]) -> str:
    scan_summary = data.get("scan_summary", {}) if isinstance(data.get("scan_summary"), dict) else {}
    extension_counts = scan_summary.get("extension_counts", [])
    extension_lines = []
    if isinstance(extension_counts, list):
        for item in extension_counts:
            if isinstance(item, dict):
                extension_lines.append(f"{item.get('extension', '')}: {item.get('count', 0)}")

    return "".join(
        [
            _section(
                "Deep Dive Scope",
                (
                    f"<p><strong>Repository:</strong> {_esc(data.get('repo_path', ''))}</p>"
                    f"<p><strong>Focus:</strong> {_esc(data.get('focus', ''))}</p>"
                    f"<p><strong>File Count:</strong> {_esc(scan_summary.get('file_count', 0))}</p>"
                    f"<p><strong>Total Lines:</strong> {_esc(scan_summary.get('line_count_total', 0))}</p>"
                    f"<p><strong>TODO/FIXME Hits:</strong> {_esc(scan_summary.get('todo_hits', 0))}</p>"
                ),
            ),
            _list_section("Top Problems", [str(i) for i in data.get("top_problems", [])]),
            _list_section("Proposed Fixes", [str(i) for i in data.get("proposed_fixes", [])]),
            _list_section("Top File Extensions", extension_lines),
            _section("Executive Summary", _paragraph(data.get("executive_summary", "Deep-dive report generated."))),
        ]
    )


def _bb_handoff_report(data: dict[str, Any]) -> str:
    return "".join(
        [
            _section(
                "Handoff Status",
                (
                    f"<p><strong>Target:</strong> {_esc(data.get('handoff_target', 'bb-agent-manager'))}</p>"
                    f"<p><strong>Status:</strong> {_esc(data.get('status', ''))}</p>"
                    f"<p><strong>Packet:</strong> {_esc(data.get('packet_path', ''))}</p>"
                    f"<p><strong>Markdown:</strong> {_esc(data.get('markdown_path', ''))}</p>"
                ),
            ),
            _list_section("Repository Targets", [str(i) for i in data.get("repo_targets", [])]),
            _section("Report Summary", _render_value(data.get("report_summary", {}))),
        ]
    )


def _cloud_multi_repo_report(data: dict[str, Any]) -> str:
    repo_lines = []
    repos = data.get("repos", [])
    if isinstance(repos, list):
        for repo in repos:
            if not isinstance(repo, dict):
                continue
            repo_lines.append(
                " | ".join(
                    [
                        str(repo.get("repo_name", "unknown")),
                        f"path={repo.get('repo_path', '')}",
                        f"files={repo.get('file_count', 0)}",
                        f"models={repo.get('model_files', 0)}",
                        f"views={repo.get('view_files', 0)}",
                    ]
                )
            )

    shared_library_lines = []
    shared = data.get("shared_libraries", [])
    if isinstance(shared, list):
        for item in shared:
            if not isinstance(item, dict):
                continue
            repos_csv = ", ".join(str(repo) for repo in item.get("repos", []))
            shared_library_lines.append(f"{item.get('library', '')}: {repos_csv}")

    return "".join(
        [
            _section(
                "Cloud Multi-Repo Scope",
                (
                    f"<p><strong>Repo Count:</strong> {_esc(data.get('repo_count', 0))}</p>"
                    f"<p><strong>Focus:</strong> {_esc(data.get('focus', ''))}</p>"
                ),
            ),
            _list_section("Repositories", repo_lines),
            _list_section("Cross-Repo Connections", [str(i) for i in data.get("cross_repo_connections", [])]),
            _list_section("Shared Libraries", shared_library_lines),
            _list_section("Model/View Hotspots", [str(i) for i in data.get("model_view_hotspots", [])]),
            _list_section("Top Problems", [str(i) for i in data.get("top_problems", [])]),
            _list_section("Proposed Fixes", [str(i) for i in data.get("proposed_fixes", [])]),
            _section("Executive Summary", _paragraph(data.get("executive_summary", "Cloud multi-repo report generated."))),
        ]
    )


def _default_report(data: dict[str, Any]) -> str:
    return _section("Raw Details", _render_value(data))


def parse_payload_json(payload_json: str) -> dict[str, Any]:
    try:
        data = json.loads(payload_json)
    except json.JSONDecodeError:
        return {"raw_text": payload_json}
    if isinstance(data, dict):
        return data
    return {"value": data}


def build_output_report_html(output_type: str, summary: str, payload_json: str) -> str:
    data = parse_payload_json(payload_json)

    parts = [
        "<article class=\"output-report\">",
        _section("Summary", _paragraph(summary or "No summary available.")),
    ]

    if output_type == "repo_audit":
        parts.append(_repo_audit_report(data))
    elif output_type == "lead":
        parts.append(_lead_report(data))
    elif output_type == "email_draft":
        parts.append(_email_report(data))
    elif output_type == "ai_search_gap":
        parts.append(_ai_gap_report(data))
    elif output_type == "content_piece":
        parts.append(_content_report(data))
    elif output_type == "deep_repo_audit":
        parts.append(_deep_repo_audit_report(data))
    elif output_type == "bb_agent_manager_handoff":
        parts.append(_bb_handoff_report(data))
    elif output_type == "cloud_multi_repo_audit":
        parts.append(_cloud_multi_repo_report(data))
    else:
        parts.append(_default_report(data))

    parts.append("</article>")
    return "".join(parts)
