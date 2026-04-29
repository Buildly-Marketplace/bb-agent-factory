from __future__ import annotations

from datetime import datetime

from app.schemas.action import ActionCreate
from app.schemas.output import BaseAgentOutput, EmailDraftOutput, LeadOutput


class LeadResearchExampleAgent:
    def __init__(self, web_research_tool) -> None:
        self.web_research_tool = web_research_tool

    def run(self, *, agent_id: int, run_id: str, objective: str) -> tuple[list[BaseAgentOutput], list[ActionCreate]]:
        now = datetime.utcnow()
        outputs: list[BaseAgentOutput] = []
        actions: list[ActionCreate] = []

        leads = self.web_research_tool.run({"objective": objective})
        for lead in leads:
            lead_output = LeadOutput(
                name=str(lead.get("lead_name", "Unknown")),
                company=str(lead.get("company", "Unknown")),
                website=str(lead.get("website", "")) or None,
                contact_url=str(lead.get("website", "")) or None,
                email=str(lead.get("contact_info", "")) or None,
                reason_fit=str(lead.get("why_they_fit", "Potential fit")),
                confidence_score=float(lead.get("confidence_score", 0.5)),
            )
            outputs.append(
                BaseAgentOutput(
                    agent_id=str(agent_id),
                    run_id=run_id,
                    output_type="lead",
                    summary=f"Lead identified: {lead_output.company}",
                    confidence_score=lead_output.confidence_score,
                    raw_data=lead_output.model_dump(),
                    created_at=now,
                )
            )
            actions.append(
                ActionCreate(
                    source_agent_id=str(agent_id),
                    source_run_id=run_id,
                    action_type="save_lead",
                    title=f"Save lead profile: {lead_output.company}",
                    summary="Store high-fit lead for review.",
                    payload=lead_output.model_dump(),
                    requires_approval=True,
                )
            )

            if lead_output.confidence_score >= 0.75:
                draft = EmailDraftOutput(
                    recipient_name=lead_output.name,
                    recipient_email=lead_output.email,
                    company=lead_output.company,
                    subject="Helping early-stage teams turn product ideas into working software",
                    body=(
                        f"Hi {lead_output.name}, I saw what {lead_output.company} is building. "
                        "Buildly helps founder-led teams move from product concept to shipped MVP."
                    ),
                )
                outputs.append(
                    BaseAgentOutput(
                        agent_id=str(agent_id),
                        run_id=run_id,
                        output_type="email_draft",
                        summary=f"Email draft created for {lead_output.name}",
                        confidence_score=lead_output.confidence_score,
                        raw_data=draft.model_dump(),
                        created_at=now,
                    )
                )
                actions.append(
                    ActionCreate(
                        source_agent_id=str(agent_id),
                        source_run_id=run_id,
                        action_type="create_email_draft",
                        title="Draft outreach email to founder",
                        summary="Personalized intro email for a high-fit Buildly prospect.",
                        payload=draft.model_dump(),
                        requires_approval=True,
                    )
                )

        return outputs, actions
