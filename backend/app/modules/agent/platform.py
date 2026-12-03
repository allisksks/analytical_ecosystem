"""Platform adapters of the agent ports and the agent journal.

Every query of the agent goes through the platform query service under the author's identity: the same guard,
data rules (row filters, masked columns), limits, cache and audit as a query typed by a person. The agent therefore
can never see more than its author.
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlglot
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PermissionDenied, ValidationFailed
from app.modules.agent import engine
from app.modules.agent.models import AgentRun
from app.modules.agent.ports import QueryFailed, QueryRejected, QueryResult, ReadyAnswer, SemanticQuery
from app.modules.agent.skills import implements
from app.modules.ai import prompts
from app.modules.ai import service as ai_service
from app.modules.ai.gateway import get_gateway
from app.modules.audit.service import record
from app.modules.connectors.models import DataSource
from app.modules.connectors.service import pool
from app.modules.iam.models import Project
from app.modules.iam.permissions import P
from app.modules.iam.policy import Principal
from app.modules.kb import service as kb_service
from app.modules.kb.models import KnowledgeItem
from app.modules.query import service as query_service
from app.modules.query.guard import GuardError
from app.modules.semantic import service as semantic_service
from app.modules.semantic.compiler import Filter

ORIGIN = "ai"
AGENT_AUTHOR = "ИИ-агент аналитических запросов"


def require_agent(principal: Principal, project: Project) -> None:
    if not principal.can(P.KB_ASK, project.id):
        raise PermissionDenied("Недостаточно прав", details={"permission": P.KB_ASK})


class PlatformData:
    dialect = "postgres"

    def __init__(self, db: AsyncSession, principal: Principal, project: Project) -> None:
        self.db, self.principal, self.project = db, principal, project
        self._sources: dict[str, DataSource] = {}

    async def _source(self, sql: str) -> tuple[DataSource, str]:
        try:
            tree = sqlglot.parse_one(sql, read="postgres")
        except sqlglot.errors.ParseError as exc:
            raise QueryFailed(f"SQL не разобран: {str(exc).splitlines()[0]}") from exc
        ctes = {c.alias_or_name.lower() for c in tree.find_all(sqlglot.exp.CTE)}
        tables = [t.name.lower() for t in tree.find_all(sqlglot.exp.Table) if t.name.lower() not in ctes]
        if not tables:
            raise QueryRejected("В запросе нет таблиц")
        table = tables[0]
        if table not in self._sources:
            try:
                src, _ = await semantic_service._source_for_table(self.db, self.principal, self.project, table, None)
            except ValidationFailed as exc:
                raise QueryRejected(exc.message) from exc
            self._sources[table] = src
        src = self._sources[table]
        dialect = (await pool.get(src)).dialect
        return src, sqlglot.transpile(sql, read="postgres", write=dialect)[0]

    async def source_sql(self, sql: str) -> tuple[str, str]:
        """(source id, SQL in the source dialect) — for SQL blocks of BI reports."""
        src, native = await self._source(sql)
        return str(src.id), native

    async def validate(self, sql: str) -> str:
        src, native = await self._source(sql)
        try:
            return await query_service.validate(self.db, self.principal, src, self.project, native)
        except GuardError as exc:
            raise QueryRejected(exc.message) from exc

    async def run(self, sql: str, *, limit: int = 5000, probe: bool = False) -> QueryResult:
        src, native = await self._source(sql)
        try:
            out = await query_service.execute(
                self.db, self.principal, src, self.project, native, origin=ORIGIN, limit=limit, use_cache=not probe
            )
        except GuardError as exc:
            raise QueryRejected(exc.message) from exc
        except (query_service.QueryFailed, query_service.QueryTimedOut) as exc:
            raise QueryFailed(exc.message) from exc
        return QueryResult(
            [c["name"] for c in out.columns],
            out.rows,
            out.executed_sql,
            out.elapsed_ms,
            out.truncated,
            out.masked_columns,
            out.query_id,
        )

    async def semantic(self, q: SemanticQuery) -> QueryResult:
        req = semantic_service.SemanticRequest(
            metrics=q.metrics,
            dimensions=q.dimensions,
            grain=q.grain,  # type: ignore[arg-type]
            date_from=q.date_from,
            date_to=q.date_to,
            filters=[Filter(k, "in", tuple(v)) for k, v in q.filters.items()],
            limit=q.limit,
        )
        try:
            res = await semantic_service.run(self.db, self.principal, self.project, req, origin=ORIGIN)
        except GuardError as exc:
            raise QueryRejected(exc.message) from exc
        except ValidationFailed as exc:
            raise QueryFailed(exc.message) from exc
        return QueryResult([c["name"] for c in res.columns], res.rows, ";\n".join(res.sql))

    async def schema(self) -> list[prompts.TableDoc]:
        src, _ = await self._source("SELECT 1 FROM events")
        return await ai_service.schema_docs(self.db, src)

    async def experiments(self) -> list[str]:
        try:
            res = await self.run("SELECT DISTINCT experiment_key FROM ab_assignments ORDER BY experiment_key")
        except (QueryFailed, QueryRejected):
            return []
        return [str(r[0]) for r in res.rows]

    async def history_days(self) -> int:
        try:
            res = await self.run("SELECT MIN(event_date) AS lo, MAX(event_date) AS hi FROM payments")
        except (QueryFailed, QueryRejected):
            return 0
        lo, hi = res.rows[0] if res.rows else (None, None)
        if lo is None or hi is None:
            return 0
        try:
            return int((hi - lo).days) + 1
        except TypeError:
            return 0


class PlatformKnowledge:
    def __init__(self, db: AsyncSession, principal: Principal, project: Project) -> None:
        self.db, self.principal, self.project = db, principal, project

    async def find(self, key: str) -> ReadyAnswer | None:
        since = datetime.now(UTC) - timedelta(hours=24)
        it = (
            await self.db.execute(
                select(KnowledgeItem)
                .where(
                    KnowledgeItem.org_id == self.principal.org_id,
                    KnowledgeItem.project_id == self.project.id,
                    KnowledgeItem.source_ref == key,
                    KnowledgeItem.created_at >= since,
                )
                .order_by(KnowledgeItem.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if it is None:
            return None
        run = (
            await self.db.execute(select(AgentRun.reply).where(AgentRun.kb_item_id == it.id).limit(1))
        ).scalar_one_or_none()
        return ReadyAnswer(str(it.id), it.title, it.summary, it.created_at.date().isoformat(), f"/kb/{it.id}", run)

    async def save(self, *, key: str, title: str, summary: str, body: str, tags: list[str]) -> str | None:
        item = await kb_service.create_item(
            self.db,
            self.principal,
            org_id=self.principal.org_id,
            project_id=self.project.id,
            type="research",
            title=title,
            summary=summary,
            body=body,
            tags=[t for t in tags if t][:12],
            author_name=AGENT_AUTHOR,
            source_ref=key,
        )
        return str(item.id)


def app_id_of(project: Project) -> str:
    scope = (project.data_scope or {}).get("app_id") or []
    return str(scope[0]) if scope else project.key


# ------------------------------------------------------------------ journal
async def conversation_state(db: AsyncSession, principal: Principal, conversation_id: str) -> dict[str, Any]:
    runs = (
        (
            await db.execute(
                select(AgentRun)
                .where(AgentRun.org_id == principal.org_id, AgentRun.conversation_id == conversation_id)
                .order_by(AgentRun.created_at.desc())
                .limit(6)
            )
        )
        .scalars()
        .all()
    )
    pending = None
    if runs and runs[0].outcome == "clarify" and runs[0].pending_slots:
        pending = {"parsed": runs[0].parsed, "slots": runs[0].pending_slots, "question": runs[0].question}
    previous = next((r.parsed for r in runs if r.outcome == "answer"), None)
    history = [{"question": r.question, "parsed": r.parsed} for r in reversed(runs) if r.outcome == "answer"]
    return {"pending": pending, "previous": previous, "history": history}


async def ask(
    db: AsyncSession,
    principal: Principal,
    project: Project,
    question: str,
    *,
    conversation_id: str | None = None,
    channel: str = "web",
    role: str = "",
) -> tuple[AgentRun, engine.AgentReply]:
    require_agent(principal, project)
    conv = conversation_id or uuid.uuid4().hex
    state = await conversation_state(db, principal, conv)
    agent = engine.Agent(
        PlatformData(db, principal, project),
        PlatformKnowledge(db, principal, project),
        get_gateway(),
        app_id=app_id_of(project),
    )
    reply = await agent.ask(engine.Context(question, role=role, channel=channel, **state))
    run = await write_trace(db, principal, project, conv, channel, role, question, reply)
    return run, reply


@implements("D5")
async def write_trace(
    db: AsyncSession,
    principal: Principal,
    project: Project,
    conversation_id: str,
    channel: str,
    role: str,
    question: str,
    reply: engine.AgentReply,
) -> AgentRun:
    run = AgentRun(
        org_id=principal.org_id,
        user_id=principal.id if principal.kind == "user" else None,
        project_id=project.id,
        conversation_id=conversation_id,
        channel=channel,
        role=role,
        question=question,
        outcome=reply.outcome,
        level=reply.level or "",
        confidence=reply.confidence,
        answer=reply.text,
        reason=reply.reason,
        rules=[r["code"] for r in reply.rules],
        sql=reply.sql or "",
        parsed=reply.parsed,
        reply=reply.as_dict(),
        pending_slots=[c["name"] for c in reply.clarify],
        escalation=reply.escalation,
        kb_item_id=uuid.UUID(reply.kb_item_id) if reply.kb_item_id else None,
        llm_used=reply.llm_used,
        degraded=reply.degraded,
        model=reply.model or "",
        elapsed_ms=reply.elapsed_ms,
    )
    if reply.outcome == "escalate":
        route_escalation(run)
    db.add(run)
    await db.flush()
    await record(
        db,
        f"agent.{reply.outcome}",
        principal=principal,
        resource_type="agent_run",
        resource_id=run.id,
        project_id=project.id,
        sql=reply.sql,
        row_count=len(reply.rows) if reply.rows else None,
        details={"level": reply.level, "confidence": reply.confidence, "rules": run.rules, "channel": channel},
    )
    return run


@implements("E2")
def route_escalation(run: AgentRun) -> None:
    """The escalation goes to the project analysts' queue: the inbox of everyone with ai:sql in the project."""
    run.escalation_status = "open"
    if run.escalation is not None:
        run.escalation = {**run.escalation, "queue": "inbox:agent_escalation", "status": "open"}


@implements("E4")
async def feedback(db: AsyncSession, principal: Principal, run_id: uuid.UUID, rating: int, comment: str) -> AgentRun:
    run = await db.get(AgentRun, run_id)
    if run is None or run.org_id != principal.org_id:
        raise ValidationFailed("Запуск агента не найден")
    if run.user_id is not None and principal.kind == "user" and run.user_id != principal.id:
        raise PermissionDenied("Оценить ответ может только автор вопроса")
    run.rating = max(-1, min(1, rating))
    run.feedback = comment[:2000]
    await db.flush()
    await record(
        db,
        "agent.feedback",
        principal=principal,
        resource_type="agent_run",
        resource_id=run.id,
        project_id=run.project_id,
        details={"rating": run.rating},
    )
    return run


@implements("F1")
async def insights(db: AsyncSession, principal: Principal, project_id: uuid.UUID, days: int = 30) -> dict[str, Any]:
    """Where the agent fails: outcomes, levels, rules that fire most, escalation reasons, negative feedback."""
    since = datetime.now(UTC) - timedelta(days=days)
    runs = (
        (
            await db.execute(
                select(AgentRun).where(
                    AgentRun.org_id == principal.org_id, AgentRun.project_id == project_id, AgentRun.created_at >= since
                )
            )
        )
        .scalars()
        .all()
    )
    total = len(runs)
    outcomes = Counter(r.outcome for r in runs)
    rules = Counter(code for r in runs for code in r.rules)
    reasons = Counter(r.reason.split(":")[0][:80] for r in runs if r.outcome in ("escalate", "refuse"))
    rated = [r for r in runs if r.rating]
    return {
        "days": days,
        "total": total,
        "outcomes": dict(outcomes),
        # closed without an analyst: answered, clarified with the author or refused by policy
        "autonomy": round(1 - outcomes.get("escalate", 0) / total, 3) if total else None,
        "levels": dict(Counter(r.level for r in runs if r.level)),
        "top_rules": rules.most_common(10),
        "top_escalation_reasons": reasons.most_common(10),
        "degraded_share": round(sum(r.degraded for r in runs) / total, 3) if total else None,
        "satisfaction": round(sum(r.rating > 0 for r in rated) / len(rated), 3) if rated else None,
        "negative": [{"id": str(r.id), "question": r.question, "feedback": r.feedback} for r in runs if r.rating < 0][
            :20
        ],
        "avg_elapsed_ms": round(sum(r.elapsed_ms for r in runs) / total) if total else None,
    }


@implements("F2")
async def suggestions(db: AsyncSession, principal: Principal, project_id: uuid.UUID) -> list[dict[str, Any]]:
    """Candidates for a new approved template: generated SQL that users liked, and questions that keep escalating.
    The agent only proposes; an analyst reviews and adds the file to ``starter_kit/agent/query_templates``."""
    runs = (
        (
            await db.execute(
                select(AgentRun)
                .where(AgentRun.org_id == principal.org_id, AgentRun.project_id == project_id)
                .order_by(AgentRun.created_at.desc())
                .limit(500)
            )
        )
        .scalars()
        .all()
    )
    out: list[dict[str, Any]] = []
    for r in runs:
        if r.level == "generated" and r.rating > 0 and r.sql:
            out.append(
                {
                    "kind": "template",
                    "run_id": str(r.id),
                    "question": r.question,
                    "draft": f"-- Черновик шаблона из одобренного ответа агента\n-- Вопрос: {r.question}\n{r.sql}",
                }
            )
    esc = Counter(r.reason.split(":")[0][:80] for r in runs if r.outcome == "escalate")
    for reason, n in esc.most_common(5):
        if n >= 3:
            out.append(
                {
                    "kind": "rule",
                    "reason": reason,
                    "count": n,
                    "draft": f"Повторяющаяся эскалация ({n} раз): «{reason}». Нужен шаблон или правило.",
                }
            )
    return out


async def open_escalations(db: AsyncSession, principal: Principal, project_id: uuid.UUID) -> list[AgentRun]:
    if not principal.can(P.AI_SQL, project_id):
        raise PermissionDenied("Очередь эскалаций доступна аналитикам проекта")
    return list(
        (
            await db.execute(
                select(AgentRun)
                .where(
                    AgentRun.org_id == principal.org_id,
                    AgentRun.project_id == project_id,
                    AgentRun.escalation_status.in_(("open", "taken")),
                )
                .order_by(AgentRun.created_at.desc())
                .limit(100)
            )
        ).scalars()
    )


async def count_open_escalations(db: AsyncSession, principal: Principal, project_id: uuid.UUID) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(AgentRun)
            .where(
                AgentRun.org_id == principal.org_id,
                AgentRun.project_id == project_id,
                AgentRun.escalation_status == "open",
            )
        )
        or 0
    )
