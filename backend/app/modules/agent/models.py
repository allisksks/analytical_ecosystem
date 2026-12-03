"""Agent journal: one row per question. The same table feeds the conversation memory (pending clarification,
previous request), the escalation queue, feedback, the improvement loop and the BI dashboard of homework 3."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, SmallInteger, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, new_id

OUTCOMES = ("answer", "clarify", "escalate", "refuse")


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(16), default="web")  # web | slack | api | exam
    role: Mapped[str] = mapped_column(String(32), default="")
    question: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(16), index=True)
    level: Mapped[str] = mapped_column(String(16), default="")
    confidence: Mapped[float | None] = mapped_column(Float)
    answer: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    rules: Mapped[list[str]] = mapped_column(JSONB, default=list)
    sql: Mapped[str] = mapped_column(Text, default="")
    parsed: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    reply: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # full reply incl. rows, chart, trace
    pending_slots: Mapped[list[str]] = mapped_column(JSONB, default=list)  # clarify: what the author must answer
    escalation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    escalation_status: Mapped[str] = mapped_column(String(16), default="")  # open | taken | resolved
    kb_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    llm_used: Mapped[bool] = mapped_column(default=False)
    degraded: Mapped[bool] = mapped_column(default=False)
    model: Mapped[str] = mapped_column(String(200), default="")
    elapsed_ms: Mapped[float] = mapped_column(Float, default=0)
    rating: Mapped[int] = mapped_column(SmallInteger, default=0)  # -1 | 0 | 1
    feedback: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=sql_text("now()"), index=True)


class MetricMap(Base):
    """Map of metrics, events, features and hypotheses of a project, edited by the analytics lead.

    The agent walks it to choose what to add to an ad hoc report (see metric_map.walk)."""

    __tablename__ = "agent_metric_maps"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True)
    nodes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    edges: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    version: Mapped[int] = mapped_column(SmallInteger, default=1)
    updated_by: Mapped[str] = mapped_column(String(320), default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), onupdate=sql_text("now()")
    )
