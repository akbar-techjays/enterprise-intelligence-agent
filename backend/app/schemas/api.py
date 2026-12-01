from __future__ import annotations

from pydantic import BaseModel, Field


class AssistantQuery(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    project_id: str | None = Field(default=None, description="Optional project context, e.g. project-b")


class FeatureDiscoveryRequest(BaseModel):
    project_id: str
    requirement: str = Field(min_length=1, max_length=8000)


class AgentResponse(BaseModel):
    intent: str
    answer: str
    clarification_required: bool
    review_status: str
    citations: list[dict]
    recommendation: dict | None = None
    requested_project: str | None = None
    errors: list[str] = []
    latency_ms: int = 0
    details: dict | None = None  # structured parts for the UI: kind, text, conflicts, open_questions, ...
    trace: list[dict]
