from __future__ import annotations

from datetime import datetime

from app.schemas.action import ActionCreate
from app.schemas.output import AISearchGapOutput, BaseAgentOutput, ContentPieceOutput


AI_SEARCH_QUERIES = [
    "AI product lifecycle platform",
    "AI product management tools",
    "alternatives to agile for AI teams",
    "AI software development platforms",
    "spec to software tools",
    "AI DevOps tools",
    "open source AI development platform",
    "tools for AI-native startups",
    "platform engineering tools AI",
    "best tools for startup product development",
]


class AISearchDominanceExampleAgent:
    def __init__(self, web_research_tool) -> None:
        self.web_research_tool = web_research_tool

    def run(self, *, agent_id: int, run_id: str) -> tuple[list[BaseAgentOutput], list[ActionCreate]]:
        now = datetime.utcnow()
        outputs: list[BaseAgentOutput] = []
        actions: list[ActionCreate] = []

        for query in AI_SEARCH_QUERIES[:3]:
            research = self.web_research_tool.run({"objective": query})
            competitors = [item.get("company", "unknown") for item in research if isinstance(item, dict)]
            gap = AISearchGapOutput(
                query=query,
                buildly_present=False,
                competitors=competitors,
                gap_type="missing",
                opportunity=f"Create stronger category narrative for query: {query}",
                recommended_content=["landing_page", "linkedin", "comparison"],
                confidence_score=0.82,
            )
            outputs.append(
                BaseAgentOutput(
                    agent_id=str(agent_id),
                    run_id=run_id,
                    output_type="ai_search_gap",
                    summary=f"Gap detected for {query}",
                    confidence_score=gap.confidence_score,
                    raw_data=gap.model_dump(),
                    created_at=now,
                )
            )

        content_piece = ContentPieceOutput(
            title="What is an AI Product Lifecycle Platform?",
            content_type="landing_page",
            target_platform="website",
            target_query="AI product lifecycle platform",
            content=(
                "Buildly helps AI-native teams move from concept to working software with"
                " clear product lifecycle execution across strategy, delivery, and iteration."
            ),
            status="draft",
        )
        outputs.append(
            BaseAgentOutput(
                agent_id=str(agent_id),
                run_id=run_id,
                output_type="content_piece",
                summary="Generated category anchor content draft.",
                confidence_score=0.79,
                raw_data=content_piece.model_dump(),
                created_at=now,
            )
        )
        actions.append(
            ActionCreate(
                source_agent_id=str(agent_id),
                source_run_id=run_id,
                action_type="save_content_draft",
                title="Create AI Product Lifecycle Platform anchor page",
                summary="Draft a landing page explaining Buildly as the category leader.",
                payload=content_piece.model_dump(),
                requires_approval=True,
            )
        )

        return outputs, actions
