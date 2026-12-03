"""Monitoring journal: runs (what the weekly check saw) and the registry of open trends (memory between runs)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, Float, ForeignKey, SmallInteger, String, Text
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, new_id

TREND_STATUSES = ("open", "watching", "closed")
RESOLUTIONS = ("", "seasonal", "expected", "resolved", "false_alarm", "confirmed")


class MonitoringRun(Base):
    __tablename__ = "monitoring_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    week: Mapped[date] = mapped_column(Date)
    trigger: Mapped[str] = mapped_column(String(16), default="manual")  # manual | schedule | api
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    signals: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # daily checks (UA cohorts, payments and data flow, matchmaking): findings, what was measured, notes
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=sql_text("now()"), index=True)


class MonitoringTrend(Base):
    """A metric that left its norm. Next runs update it instead of raising it again; a closed one stays quiet."""

    __tablename__ = "monitoring_trends"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    metric: Mapped[str] = mapped_column(String(64), index=True)
    direction: Mapped[str] = mapped_column(String(8))  # up | down
    since: Mapped[date | None] = mapped_column(Date)
    last_week: Mapped[date | None] = mapped_column(Date)
    weeks_outside: Mapped[int] = mapped_column(SmallInteger, default=0)
    cumulative: Mapped[float] = mapped_column(Float, default=0)
    deviation: Mapped[float | None] = mapped_column(Float)
    bad: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    resolution: Mapped[str] = mapped_column(String(16), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[str] = mapped_column(String(320), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=sql_text("now()"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sql_text("now()"), onupdate=sql_text("now()")
    )
