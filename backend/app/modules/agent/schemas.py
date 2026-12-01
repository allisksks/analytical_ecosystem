from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.core.schemas import Schema


class AgentAskIn(Schema):
    project_id: uuid.UUID
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=64)
    channel: Literal["web", "slack", "api"] = "web"
    role: str = Field(default="", max_length=32)


class AgentStepOut(Schema):
    skill: str
    name: str
    status: str
    detail: str = ""
    ms: float = 0


class AgentRuleOut(Schema):
    code: str
    title: str


class AgentClarifyOut(Schema):
    name: str
    question: str
    options: list[str]


class AgentReplyOut(Schema):
    run_id: uuid.UUID
    conversation_id: str
    outcome: Literal["answer", "clarify", "escalate", "refuse"]
    text: str
    reason: str
    message: str  # ready-to-send text for chat channels (Slack via n8n)
    rules: list[AgentRuleOut] = Field(default_factory=list)
    confidence: float | None = None
    level: str | None = None
    echo: str = ""
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    chart: dict[str, Any] | None = None
    clarify: list[AgentClarifyOut] = Field(default_factory=list)
    escalation: dict[str, Any] | None = None
    alternative: str = ""
    notes: list[str] = Field(default_factory=list)
    kb_item_id: str | None = None
    trace: list[AgentStepOut] = Field(default_factory=list)
    llm_used: bool = False
    degraded: bool = False
    model: str | None = None
    elapsed_ms: float = 0


class AgentFeedbackIn(Schema):
    rating: Literal[-1, 0, 1]
    comment: str = Field(default="", max_length=2000)


class AgentRunOut(Schema):
    id: uuid.UUID
    conversation_id: str
    channel: str
    role: str
    question: str
    outcome: str
    level: str
    confidence: float | None
    answer: str
    reason: str
    rules: list[str]
    escalation_status: str
    rating: int
    feedback: str
    degraded: bool
    elapsed_ms: float
    created_at: datetime


class AgentRunDetailOut(AgentRunOut):
    sql: str
    reply: dict[str, Any]
    escalation: dict[str, Any] | None


class EscalationUpdateIn(Schema):
    status: Literal["taken", "resolved"]
    comment: str = Field(default="", max_length=4000)


class AgentStatusOut(Schema):
    llm_enabled: bool
    mode: Literal["full", "rules"]
    model: str | None
    threshold: float
    skills: int
    templates: int


class ReportOut(Schema):
    dashboard_id: uuid.UUID
    title: str
    url: str
    widgets: int


class MapNode(Schema):
    id: str = Field(min_length=1, max_length=64)
    kind: Literal["metric", "event", "feature", "hypothesis", "note"]
    ref: str = ""
    label: str = ""
    x: float = 0
    y: float = 0
    note: str = ""
    layer: Literal["", "mechanic", "experience", "outcome"] = ""


class MapEdge(Schema):
    id: str = ""
    source: str
    target: str
    relation: Literal["drives", "part_of", "leading", "measures", "correlates"] = "drives"
    sign: Literal["+", "-", "?"] = "?"
    note: str = ""


class MetricMapIn(Schema):
    nodes: list[MapNode] = Field(max_length=300)
    edges: list[MapEdge] = Field(max_length=1000)


class MetricMapOut(MetricMapIn):
    version: int = 0
    updated_by: str = ""
    updated_at: datetime | None = None
    can_edit: bool = False
    is_default: bool = False


class CatalogItem(Schema):
    ref: str
    label: str


class MapCatalogOut(Schema):
    metrics: list[CatalogItem]
    events: list[CatalogItem]
    relations: dict[str, str]
