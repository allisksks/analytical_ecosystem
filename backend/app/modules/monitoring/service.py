"""Monitoring run: signals → trend registry (memory) → stored run. Used by the API, the UI and the n8n schedule."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, PermissionDenied, ValidationFailed
from app.modules.agent.platform import PlatformData
from app.modules.agent.report import load_map
from app.modules.audit.service import record
from app.modules.iam.models import Project
from app.modules.iam.permissions import P
from app.modules.iam.policy import Principal
from app.modules.monitoring.models import RESOLUTIONS, MonitoringRun, MonitoringTrend
from app.modules.monitoring.signals import Monitor, Signal, summary


def require_view(principal: Principal, project: Project) -> None:
    if not (principal.can(P.SEMANTIC_VIEW, project.id) or principal.can(P.KB_ASK, project.id)):
        raise PermissionDenied("Нет доступа к мониторингу проекта")


def require_decide(principal: Principal, project_id: uuid.UUID | None) -> None:
    """Analysts decide on trends; a channel service token (Slack buttons via n8n) acts for the person who pressed."""
    if principal.can(P.AI_SQL, project_id):
        return
    if principal.kind == "token" and principal.can(P.KB_ASK, project_id):
        return
    raise PermissionDenied("Решения по трендам принимает аналитик проекта")


async def _apply_registry(db: AsyncSession, principal: Principal, project: Project, signals: list[Signal]) -> None:
    trends = list(
        (
            await db.execute(
                select(MonitoringTrend).where(
                    MonitoringTrend.org_id == principal.org_id, MonitoringTrend.project_id == project.id
                )
            )
        ).scalars()
    )
    for s in signals:
        if s.status not in ("watch", "red"):
            continue
        since = date.fromisoformat(s.since) if s.since else None
        same = [t for t in trends if t.metric == s.metric and t.direction == s.direction]
        live = next((t for t in same if t.status in ("open", "watching")), None)
        closed = next((t for t in same if t.status == "closed" and t.since == since), None)
        if closed is not None and live is None:
            # the lead already closed this very streak («seasonal», «expected»…): do not raise it again
            s.trend_id, s.trend_status, s.suppressed = str(closed.id), "closed", True
            closed.last_week, closed.weeks_outside, closed.cumulative = (
                date.fromisoformat(s.week or ""),
                s.weeks_outside,
                s.cumulative,
            )
            continue
        if live is None:
            live = MonitoringTrend(
                org_id=principal.org_id,
                project_id=project.id,
                metric=s.metric,
                direction=s.direction,
                since=since,
                status="open",
            )
            db.add(live)
            trends.append(live)
        live.last_week = date.fromisoformat(s.week) if s.week else None
        live.weeks_outside, live.cumulative, live.deviation, live.bad = (
            s.weeks_outside,
            s.cumulative,
            s.deviation,
            s.bad,
        )
        await db.flush()
        s.trend_id, s.trend_status = str(live.id), live.status


async def run(
    db: AsyncSession, principal: Principal, project: Project, *, trigger: str = "manual", today: date | None = None
) -> MonitoringRun:
    require_view(principal, project)
    monitor = Monitor(PlatformData(db, principal, project), await load_map(db, principal, project), today=today)
    signals = await monitor.run()
    await _apply_registry(db, principal, project, signals)
    r = MonitoringRun(
        org_id=principal.org_id,
        project_id=project.id,
        week=monitor.week,
        trigger=trigger,
        summary=summary(signals),
        signals=[s.as_dict() for s in signals],
    )
    db.add(r)
    await db.flush()
    await record(
        db,
        "monitoring.run",
        principal=principal,
        resource_type="monitoring_run",
        resource_id=r.id,
        project_id=project.id,
        details={"week": monitor.week.isoformat(), **r.summary, "trigger": trigger},
    )
    return r


async def decide(
    db: AsyncSession, principal: Principal, trend_id: uuid.UUID, status: str, resolution: str, note: str
) -> MonitoringTrend:
    t = await db.get(MonitoringTrend, trend_id)
    if t is None or t.org_id != principal.org_id:
        raise NotFoundError("Тренд не найден")
    require_decide(principal, t.project_id)
    if resolution not in RESOLUTIONS:
        raise ValidationFailed("Неизвестное решение")
    t.status, t.resolution, t.note = status, resolution if status == "closed" else "", note[:2000]
    t.decided_by = principal.label
    await db.flush()
    await record(
        db,
        "monitoring.decision",
        principal=principal,
        resource_type="monitoring_trend",
        resource_id=t.id,
        project_id=t.project_id,
        details={"status": status, "resolution": resolution, "metric": t.metric},
    )
    return t


def digest(run: MonitoringRun, base_url: str = "") -> dict[str, Any]:
    """What n8n posts: worsened and improved signals separately, closed trends excluded."""
    sigs = [s for s in run.signals if s["status"] in ("red", "watch") and not s.get("suppressed")]
    return {
        "week": run.week.isoformat(),
        "summary": run.summary,
        "worse": [s for s in sigs if s["bad"]],
        "better": [s for s in sigs if not s["bad"]],
        "link": f"{base_url}/monitoring" if base_url else "/monitoring",
    }
