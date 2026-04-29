from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class BaseAgentOutput(BaseModel):
    agent_id: str
    run_id: str
    output_type: str
    summary: str
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    raw_data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class LeadOutput(BaseModel):
    name: str
    company: str
    role: str | None = None
    website: str | None = None
    contact_url: str | None = None
    email: str | None = None
    reason_fit: str
    confidence_score: float = Field(ge=0.0, le=1.0)


class EmailDraftOutput(BaseModel):
    recipient_name: str
    recipient_email: str | None = None
    company: str | None = None
    subject: str
    body: str
    tone: str = "helpful, concise, founder-to-founder"
    requires_approval: bool = True


class GitHubIssueDraftOutput(BaseModel):
    repo: str
    title: str
    description: str
    labels: list[str] = Field(default_factory=list)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    requires_approval: bool = True


class ContentPieceOutput(BaseModel):
    title: str
    content_type: Literal["blog", "linkedin", "docs", "comparison", "landing_page"]
    target_platform: str
    target_query: str | None = None
    content: str
    status: Literal["draft", "approved", "published"] = "draft"


class AISearchGapOutput(BaseModel):
    query: str
    buildly_present: bool
    competitors: list[str]
    gap_type: Literal["missing", "weak", "misaligned", "strong"]
    opportunity: str
    recommended_content: list[str]
    confidence_score: float = Field(ge=0.0, le=1.0)


class RepoAuditOutput(BaseModel):
    repo_path: str
    summary: str
    security_findings: list[str] = Field(default_factory=list)
    duplicate_code_findings: list[str] = Field(default_factory=list)
    inefficiency_findings: list[str] = Field(default_factory=list)
    missing_test_findings: list[str] = Field(default_factory=list)
    recommended_refactor_path: list[str] = Field(default_factory=list)
    suggested_issues: list[GitHubIssueDraftOutput] = Field(default_factory=list)
