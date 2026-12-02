"""Monitoring API: run the weekly check, read the last run, decide on trends; /digest is what n8n calls."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from app.core.errors import NotFoundError
from app.core.schemas import Schema
from app.modules.iam.deps import DB, CurrentPrincipal
from app.modules.monitoring import service
from app.modules.monitoring.models import MonitoringRun, MonitoringTrend
from app.modules.query.service import load_project

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


class MonitoringRunOut(Schema):
    id: uuid.UUID
    week: date
    trigger: str
    summary: dict[str, int]
    signals: list[dict[str, Any]]
    checks: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime


class MonitoringTrendOut(Schema):
    id: uuid.UUID
    metric: str
    direction: str
    since: date | None
    last_week: date | None
    weeks_outside: int
    cumulative: float
    deviation: float | None
    bad: bool
    status: str
    resolution: str
    note: str
    decided_by: str
    updated_at: datetime


class MonitoringDecisionIn(Schema):
    status: Literal["open", "watching", "closed"]
    resolution: Literal["", "seasonal", "expected", "resolved", "false_alarm", "confirmed"] = ""
    note: str = Field(default="", max_length=2000)


@router.post("/run", response_model=MonitoringRunOut, summary="Run the weekly check now (signals + trend registry)")
async def run(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> MonitoringRun:
    project = await load_project(db, principal, project_id)
    assert project is not None
    r = await service.run(db, principal, project, trigger="manual")
    await db.commit()
    return r


@router.get("/latest", response_model=MonitoringRunOut | None, summary="The last stored run of the project")
async def latest(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> MonitoringRun | None:
    project = await load_project(db, principal, project_id)
    assert project is not None
    service.require_view(principal, project)
    return (
        await db.execute(
            select(MonitoringRun)
            .where(MonitoringRun.org_id == principal.org_id, MonitoringRun.project_id == project_id)
            .order_by(MonitoringRun.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


@router.post("/digest", summary="Run the check and return the digest for the e-mail (n8n schedule)")
async def digest(
    principal: CurrentPrincipal,
    db: DB,
    project_id: uuid.UUID,
    base_url: str = "",
    trigger: str = "schedule",
    mode: Literal["weekly", "daily"] = "weekly",
) -> dict[str, Any]:
    project = await load_project(db, principal, project_id)
    assert project is not None
    r = await service.run(db, principal, project, trigger=trigger[:16])
    await db.commit()
    return service.digest(r, base_url.rstrip("/"), mode)


@router.get("/digest/latest", summary="The digest of the last stored run, without running the check again")
async def digest_latest(
    principal: CurrentPrincipal,
    db: DB,
    project_id: uuid.UUID,
    base_url: str = "",
    mode: Literal["weekly", "daily"] = "weekly",
) -> dict[str, Any]:
    """What the approval link of a digest e-mail publishes: exactly the run the owner saw as a draft."""
    project = await load_project(db, principal, project_id)
    assert project is not None
    service.require_view(principal, project)
    run_ = (
        await db.execute(
            select(MonitoringRun)
            .where(MonitoringRun.org_id == principal.org_id, MonitoringRun.project_id == project_id)
            .order_by(MonitoringRun.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if run_ is None:
        raise NotFoundError("Мониторинг ещё не запускался")
    return service.digest(run_, base_url.rstrip("/"), mode)


@router.get("/trends", response_model=list[MonitoringTrendOut], summary="Registry of trends: open, watched and closed")
async def trends(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> list[MonitoringTrend]:
    project = await load_project(db, principal, project_id)
    assert project is not None
    service.require_view(principal, project)
    return list(
        (
            await db.execute(
                select(MonitoringTrend)
                .where(MonitoringTrend.org_id == principal.org_id, MonitoringTrend.project_id == project_id)
                .order_by(MonitoringTrend.updated_at.desc())
                .limit(200)
            )
        ).scalars()
    )


@router.post("/trends/{trend_id}", response_model=MonitoringTrendOut, summary="Decide on a trend: watch it or close it")
async def decide(
    trend_id: uuid.UUID, body: MonitoringDecisionIn, principal: CurrentPrincipal, db: DB
) -> MonitoringTrend:
    t = await service.decide(db, principal, trend_id, body.status, body.resolution, body.note)
    await db.commit()
    await db.refresh(t)
    return t
