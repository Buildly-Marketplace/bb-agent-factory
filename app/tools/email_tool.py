from __future__ import annotations


class EmailTool:
    def run(self, payload: dict[str, object]) -> list[dict[str, str]]:
        leads = payload.get("leads", [])
        drafts: list[dict[str, str]] = []
        for lead in leads if isinstance(leads, list) else []:
            drafts.append(
                {
                    "lead_name": str(lead.get("lead_name", "Unknown")),
                    "company": str(lead.get("company", "Unknown")),
                    "draft_email": f"Hi {lead.get('lead_name', 'there')}, I noticed {lead.get('company', 'your company')} may benefit from Buildly Labs.",
                    "approval_status": "pending",
                }
            )
        return drafts
