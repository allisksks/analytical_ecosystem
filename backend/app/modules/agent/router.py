"""Agent API: one entry point for every channel (web chat, Telegram through n8n, scripts)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.core.errors import NotFoundError, PermissionDenied
from app.modules.agent import engine, platform
from app.modules.agent.knowledge import load_pack
from app.modules.agent.models import AgentRun
from app.modules.agent.passport import passport
from app.modules.agent.schemas import (
    AgentAskIn,
    AgentFeedbackIn,
    AgentReplyOut,
    AgentRunDetailOut,
    AgentRunOut,
    AgentStatusOut,
    EscalationUpdateIn,
)
from app.modules.agent.skills import SKILLS
from app.modules.ai.gateway import get_gateway
from app.modules.audit.service import record
from app.modules.iam.deps import DB, CurrentPrincipal
from app.modules.iam.permissions import P
from app.modules.query.service import load_project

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


@router.get("/suggestions", summary="Drafts of new templates and rules (F2)")
async def suggestions(principal: CurrentPrincipal, db: DB, project_id: uuid.UUID) -> list[dict[str, Any]]:
    await load_project(db, principal, project_id)
    if not principal.can(P.AI_SQL, project_id):
        raise PermissionDenied("Предложения доступны аналитикам проекта")
    return await platform.suggestions(db, principal, project_id)


@router.get("/passport", summary="Agent passport: skills, rules, templates, autonomy policy")
async def get_passport(principal: CurrentPrincipal) -> dict[str, Any]:
    return passport()
