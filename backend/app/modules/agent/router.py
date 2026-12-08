"""Agent API: one entry point for every channel (web chat, n8n workflows, scripts)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.core.errors import NotFoundError, PermissionDenied, ValidationFailed
from app.modules.agent import engine, metric_map, platform, quality, report
from app.modules.agent.knowledge import load_pack
from app.modules.agent.models import AgentRun, MetricMap
from app.modules.agent.passport import passport
from app.modules.agent.schemas import (
    AgentAskIn,
    AgentFeedbackIn,
    AgentReplyOut,
    AgentRunDetailOut,
    AgentRunOut,
    AgentStatusOut,
    CatalogItem,
    EscalationUpdateIn,
    MapCatalogOut,
    MetricMapIn,
    MetricMapOut,
    ReportOut,
)
from app.modules.agent.skills import SKILLS
from app.modules.ai.gateway import get_gateway
from app.modules.audit.service import record
from app.modules.bi import service as bi_service
from app.modules.ems.models import Event
from app.modules.iam.deps import DB, CurrentPrincipal
from app.modules.iam.permissions import P
from app.modules.query.service import load_project
from app.modules.semantic.models import Metric

router = APIRouter(prefix="/agent", tags=["agent"])


@router.get("/status", response_model=AgentStatusOut, summary="Agent mode: with a model or rules only")
async def status(principal: CurrentPrincipal) -> AgentStatusOut:
    gw = get_gateway()
    return AgentStatusOut(
        llm_enabled=gw.enabled,
        mode="full" if gw.enabled else "rules",
        model=gw.s.ai_chat_model.rstrip("/").split("/")[-2 if gw.s.ai_chat_model.endswith("/latest") else -1]
        if gw.enabled
        else None,
        threshold=0.7,
        skills=len(SKILLS),
        templates=len(load_pack().templates),
    )


@router.post("/ask", response_model=AgentReplyOut, summary="Ask the agent a question about the project's data")
async def ask(body: AgentAskIn, principal: CurrentPrincipal, db: DB) -> AgentReplyOut:
    project = await load_project(db, principal, body.project_id)
    assert project is not None
    run, reply = await platform.ask(
        db,
        principal,
        project,
        body.question,
        conversation_id=body.conversation_id,
        channel=body.channel,
        role=body.role,
    )
    return AgentReplyOut(
        run_id=run.id,
        conversation_id=run.conversation_id,
        message=engine.publish(reply, body.channel),
        **reply.as_dict(),
    )


async def _run(db: DB, principal: CurrentPrincipal, run_id: uuid.UUID) -> AgentRun:
    run = await db.get(AgentRun, run_id)
    if run is None or run.org_id != principal.org_id:
        raise NotFoundError("Запуск агента не найден")
    own = run.user_id == principal.id
    # a channel service token (n8n) asks on behalf of chat users: it may act on the runs it created,
    # which have no platform user, and only inside its own project
    own = own or (
        principal.kind == "token"
        and run.user_id is None
        and run.channel != "web"
        and principal.can(P.KB_ASK, run.project_id)
    )
    if not own and not principal.can(P.AI_SQL, run.project_id):
        raise PermissionDenied("Запуск агента доступен автору вопроса и аналитикам проекта")
    return run


@router.post("/runs/{run_id}/feedback", response_model=AgentRunOut, summary="Rate an answer (skill E4)")
async def feedback(run_id: uuid.UUID, body: AgentFeedbackIn, principal: CurrentPrincipal, db: DB) -> AgentRun:
    await _run(db, principal, run_id)
    return await platform.feedback(db, principal, run_id, body.rating, body.comment)


@router.get("/runs", response_model=list[AgentRunOut], summary="Agent journal: my questions, or all for analysts")
async def runs(
    principal: CurrentPrincipal,
    db: DB,
    project_id: uuid.UUID,
    limit: int = Query(50, le=500),
    conversation_id: str | None = None,
) -> list[AgentRun]:
    await load_project(db, principal, project_id)
    q = select(AgentRun).where(AgentRun.org_id == principal.org_id, AgentRun.project_id == project_id)
    if not principal.can(P.AI_SQL, project_id):
        q = q.where(AgentRun.user_id == principal.id)
    if conversation_id:
        q = q.where(AgentRun.conversation_id == conversation_id)
    return list((await db.execute(q.order_by(AgentRun.created_at.desc()).limit(limit))).scalars())


@router.get("/runs/{run_id}", response_model=AgentRunDetailOut, summary="One run with trace, SQL and result")
async def run_detail(run_id: uuid.UUID, principal: CurrentPrincipal, db: DB) -> AgentRun:
    return await _run(db, principal, run_id)


@router.get("/escalations", response_model=list[AgentRunDetailOut], summary="Escalation queue of the project (E2)")
async def escalations(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> list[AgentRun]:
    await load_project(db, principal, project_id)
    return await platform.open_escalations(db, principal, project_id)


@router.post("/escalations/{run_id}", response_model=AgentRunOut, summary="Take or resolve an escalation")
async def update_escalation(
    run_id: uuid.UUID, body: EscalationUpdateIn, principal: CurrentPrincipal, db: DB
) -> AgentRun:
    run = await _run(db, principal, run_id)
    if not principal.can(P.AI_SQL, run.project_id) or not run.escalation_status:
        raise PermissionDenied("Эскалацию берёт в работу аналитик проекта")
    run.escalation_status = body.status
    run.escalation = {
        **(run.escalation or {}),
        "status": body.status,
        "analyst": principal.label,
        "analyst_comment": body.comment,
    }
    await db.flush()
    await record(
        db,
        f"agent.escalation_{body.status}",
        principal=principal,
        resource_type="agent_run",
        resource_id=run.id,
        project_id=run.project_id,
    )
    return run


@router.get("/insights", summary="What to improve: outcomes, rules, escalation reasons (F1)")
async def insights(
    principal: CurrentPrincipal, db: DB, project_id: uuid.UUID, days: int = Query(30, le=365)
) -> dict[str, Any]:
    await load_project(db, principal, project_id)
    if not principal.can(P.AI_SQL, project_id):
        raise PermissionDenied("Аналитика журнала доступна аналитикам проекта")
    return await platform.insights(db, principal, project_id, days)


@router.get("/quality", summary="Dashboard of the agent's own work: metrics, failures, what needs a human")
async def quality_dashboard(
    principal: CurrentPrincipal, db: DB, project_id: uuid.UUID, days: int = Query(30, ge=1, le=90)
) -> dict[str, Any]:
    await load_project(db, principal, project_id)
    if not principal.can(P.AI_SQL, project_id):
        raise PermissionDenied("Качество агента доступно аналитикам проекта")
    since = datetime.now(UTC) - timedelta(days=2 * days)
    base = select(AgentRun).where(AgentRun.org_id == principal.org_id, AgentRun.project_id == project_id)
    recent = (await db.execute(base.where(AgentRun.created_at >= since))).scalars().all()
    # an escalation older than the window still waits for a human
    waiting = (
        (await db.execute(base.where(AgentRun.created_at < since, AgentRun.escalation_status.in_(("open", "taken")))))
        .scalars()
        .all()
    )
    return quality.build([quality.from_row(r) for r in [*recent, *waiting]], days=days)


@router.get("/suggestions", summary="Drafts of new templates and rules (F2)")
async def suggestions(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> list[dict[str, Any]]:
    await load_project(db, principal, project_id)
    if not principal.can(P.AI_SQL, project_id):
        raise PermissionDenied("Предложения доступны аналитикам проекта")
    return await platform.suggestions(db, principal, project_id)


@router.get("/passport", summary="Agent passport: skills, rules, templates, autonomy policy")
async def get_passport(principal: CurrentPrincipal) -> dict[str, Any]:
    return passport()


# ------------------------------------------------------------------ ad hoc report in BI (D2, E5)
@router.post("/runs/{run_id}/report", response_model=ReportOut, summary="Build an ad hoc BI report from an answer")
async def build_report(run_id: uuid.UUID, principal: CurrentPrincipal, db: DB) -> ReportOut:
    run = await _run(db, principal, run_id)
    if run.outcome != "answer" or run.project_id is None:
        raise ValidationFailed("Отчёт собирается только по ответу агента")
    project = await load_project(db, principal, run.project_id)
    assert project is not None
    if not bi_service.can_create(principal, project.id):
        raise PermissionDenied("Нет прав на создание дашбордов в проекте")
    dash = await report.create_report(db, principal, project, run, platform.PlatformData(db, principal, project))
    await record(
        db,
        "agent.report",
        principal=principal,
        resource_type="dashboard",
        resource_id=dash.id,
        project_id=project.id,
        details={"run_id": str(run.id), "widgets": len(dash.widgets)},
    )
    await db.commit()
    return ReportOut(dashboard_id=dash.id, title=dash.title, url=f"/bi?d={dash.id}", widgets=len(dash.widgets))


# ------------------------------------------------------------------ metric map (edited by the analytics lead)
async def _map_row(db: DB, principal: CurrentPrincipal, project_id: uuid.UUID) -> MetricMap | None:
    return (
        await db.execute(
            select(MetricMap).where(MetricMap.org_id == principal.org_id, MetricMap.project_id == project_id)
        )
    ).scalar_one_or_none()


@router.get("/metric-map", response_model=MetricMapOut, summary="Metric map of the project (default if not edited yet)")
async def get_metric_map(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> MetricMapOut:
    await load_project(db, principal, project_id)
    can_edit = principal.can(P.SEMANTIC_EDIT, project_id)
    row = await _map_row(db, principal, project_id)
    if row is None:
        doc = metric_map.validate(metric_map.default_map())
        return MetricMapOut(**doc, can_edit=can_edit, is_default=True)
    return MetricMapOut(
        nodes=row.nodes,
        edges=row.edges,
        version=row.version,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
        can_edit=can_edit,
    )


@router.put("/metric-map", response_model=MetricMapOut, summary="Save the metric map (analytics lead)")
async def put_metric_map(body: MetricMapIn, principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> MetricMapOut:
    await load_project(db, principal, project_id)
    if not principal.can(P.SEMANTIC_EDIT, project_id):
        raise PermissionDenied("Карту метрик правит лид аналитики", details={"permission": P.SEMANTIC_EDIT})
    keys = {k for (k,) in (await db.execute(select(Metric.key).where(Metric.org_id == principal.org_id))).all()}
    try:
        doc = metric_map.validate(body.model_dump(), keys or None)
    except metric_map.MapError as exc:
        raise ValidationFailed(str(exc)) from exc
    row = await _map_row(db, principal, project_id)
    if row is None:
        row = MetricMap(org_id=principal.org_id, project_id=project_id, version=0)
        db.add(row)
    row.nodes, row.edges = doc["nodes"], doc["edges"]
    row.version = (row.version or 0) + 1
    row.updated_by = principal.label
    await db.flush()
    await record(
        db,
        "agent.metric_map",
        principal=principal,
        resource_type="metric_map",
        resource_id=row.id,
        project_id=project_id,
        details={"nodes": len(doc["nodes"]), "edges": len(doc["edges"]), "version": row.version},
    )
    await db.commit()
    await db.refresh(row)
    return MetricMapOut(
        nodes=row.nodes,
        edges=row.edges,
        version=row.version,
        updated_by=row.updated_by,
        updated_at=row.updated_at,
        can_edit=True,
    )


@router.get("/metric-map/catalog", response_model=MapCatalogOut, summary="Metrics and events the map can refer to")
async def metric_map_catalog(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> MapCatalogOut:
    await load_project(db, principal, project_id)
    metrics = (
        await db.execute(select(Metric.key, Metric.name).where(Metric.org_id == principal.org_id).order_by(Metric.key))
    ).all()
    events = (
        await db.execute(
            select(Event.name, Event.description).where(Event.project_id == project_id).order_by(Event.name)
        )
    ).all()
    items = [CatalogItem(ref=k, label=n) for k, n in metrics] or [
        CatalogItem(ref=m.key, label=m.name) for m in load_pack().metrics.values()
    ]
    return MapCatalogOut(
        metrics=items,
        events=[CatalogItem(ref=n, label=n) for n, _ in events],
        relations=metric_map.RELATIONS,
    )
