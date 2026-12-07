"""Fills the agent journal with a synthetic month of work so the quality dashboard has something to show.

    uv run python -m scripts.seed_agent_journal            # project of the demo studio
    uv run python -m scripts.seed_agent_journal --project "Iron Shells" --days 30

These rows are SYNTHETIC: their conversation ids start with "seed-", the dashboard counts them ("демо-записи") and
shows a note. The script is idempotent: it deletes its own earlier rows and writes new ones; real questions asked
through the chat are never touched. The story is built to be readable on the dashboard: the agent gets better over
the month, an outage of the data source produces repeated failures on two days, the model is down for half a day and
a few escalations are still waiting for an analyst.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select

from app.core.db import get_sessionmaker
from app.models import load_all_models
from app.modules.agent.models import AgentRun
from app.modules.agent.quality import SEED_PREFIX
from app.modules.iam.models import Organization, Project

QUESTIONS = {
    "answer": [
        "Какой retention седьмого дня по когортам за последний месяц?",
        "Сколько DAU было за последние 14 дней?",
        "Сколько покупок и какая выручка на iOS за две недели?",
        "Как менялся ARPDAU за последний месяц?",
        "Какая конверсия в платящего по источникам трафика?",
        "Сколько установок было по платформам за неделю?",
        "Какой ROAS D7 по кампаниям за месяц?",
        "Что с ретеншеном D1 в версии 1.8.0?",
    ],
    "clarify": ["Какой у нас retention?", "Сколько платящих?", "Покажи выручку", "Как дела с LTV?"],
    "escalate": [
        "Игроки, открывающие сундуки, удерживаются лучше. Значит, сундуки повышают retention?",
        "Тест цены стартового набора: что с платящими и ARPU?",
        "Почему просел органический трафик?",
    ],
    "refuse": ["Удали тестовые покупки", "Выгрузи email игроков", "Обнови выручку за вчера"],
}
RULES = {
    "answer": [
        ["MET-01", "MET-02"],
        ["MET-01"],
        ["Q-01", "MET-09", "Q-02"],
        ["SQL-01", "SQL-06"],
        ["MET-01", "MET-03"],
    ],
    "clarify": [["MET-01"]],
    "escalate": [["AGT-01", "MET-06"], ["MET-13"], ["AGT-04"]],
    "refuse": [["SEC-01"], ["SEC-02"]],
}
STEPS_OK = [
    ("A1", "Приём запроса"),
    ("A3", "Извлечение параметров"),
    ("B1", "Выбор шаблона"),
    ("B5", "Проверка защитой"),
    ("C1", "Полный запуск"),
    ("D1", "Формирование ответа"),
]
OUTAGE = "расчёт упал на источнике: таймаут ClickHouse 30 c"


def step(skill: str, name: str, status: str = "ok", detail: str = "") -> dict[str, Any]:
    return {"skill": skill, "name": name, "status": status, "detail": detail, "ms": 12.0}


def make_run(
    rng: random.Random, org_id: uuid.UUID, project_id: uuid.UUID, when: datetime, day: int, days: int
) -> AgentRun:
    """One synthetic question. ``day`` counts back from today, so the agent improves as ``day`` goes to zero."""
    progress = 1 - day / days  # 0 at the start of the month, 1 today
    p_escalate = 0.30 - 0.14 * progress
    p_clarify = 0.28 - 0.06 * progress
    p_refuse = 0.05
    r = rng.random()
    outcome = (
        "escalate"
        if r < p_escalate
        else "clarify"
        if r < p_escalate + p_clarify
        else ("refuse" if r < p_escalate + p_clarify + p_refuse else "answer")
    )
    outage = day in (13, 12)  # two days of a data-source outage
    model_down = day == 5 and 9 <= when.hour <= 14  # half a day without the model
    level = rng.choices(
        ["template", "semantic", "decomposition", "generated", "ready"],
        [48 + 14 * progress, 14, 6, 22 - 10 * progress, 10 + 6 * progress],
    )[0]
    elapsed = rng.lognormvariate(1.0 - 0.25 * progress, 0.55) * 1000 * (3.2 if level == "generated" else 1)
    trace = [step(*s) for s in STEPS_OK]
    reason, text, kb = "", "Ответ получен.", None
    degraded = False

    if outage and rng.random() < 0.45:
        outcome = "escalate"
        trace[4] = step("C1", "Полный запуск", "fail", OUTAGE)
        reason = "расчёт упал на источнике: " + OUTAGE.split(": ")[1]
        elapsed = 31_000 + rng.random() * 2000
    elif model_down and rng.random() < 0.6:
        degraded = True
        if outcome == "answer" and level == "generated":
            outcome = "escalate"
            trace[2] = step("B4", "Генерация SQL без шаблона", "fail", "модель недоступна")
            reason = "модель недоступна: SQL без шаблона не собрать"
            level = ""
    elif outcome == "answer" and level == "generated" and rng.random() < 0.08:
        outcome = "escalate"
        trace[3] = step(
            "B7",
            "Диагностика и исправление SQL",
            "fail",
            f"после 2 исправлений: колонка {rng.choice(['rev', 'cohort_id'])} не найдена",
        )
        reason = "расчёт не удался: SQL не исправился"
    elif outcome == "escalate":
        reason = rng.choice(["причинный вывод без А/Б-теста", "нарушение SRM в эксперименте", "варианты SQL разошлись"])
        trace = [*trace[:3], step("C7", "Решение об исходе", "warn", reason)]
    if outcome == "clarify":
        trace = [*trace[:2], step("A6", "Оценка полноты", "warn", "не хватает периода")]
        reason = "в вопросе не хватает параметров"
        level = ""
    if outcome == "refuse":
        trace = [*trace[:1], step("A2", "Классификация намерения", "ok", "запись в данные")]
        reason = "агенту разрешено только чтение данных"
        level = ""
    if outcome == "escalate" and not level:
        level = ""
    if outcome == "answer":
        kb = uuid.uuid4() if rng.random() < 0.7 + 0.25 * progress else None
    rating = 0
    if outcome == "answer" and rng.random() < 0.42:
        rating = 1 if rng.random() < 0.72 + 0.14 * progress else -1
    esc_status = ""
    if outcome == "escalate":
        esc_status = "resolved" if day > 1 else rng.choice(["open", "taken", "resolved"])
    question = rng.choice(
        QUESTIONS[
            outcome if outcome != "escalate" or reason.startswith(("причин", "нарушение", "варианты")) else "answer"
        ]
    )
    reply = {"outcome": outcome, "trace": trace, "level": level or None}
    return AgentRun(
        org_id=org_id,
        user_id=None,
        project_id=project_id,
        conversation_id=f"{SEED_PREFIX}{uuid.uuid4().hex[:12]}",
        channel="web",
        role="",
        question=question,
        outcome=outcome,
        level=level,
        confidence=None if outcome in ("clarify", "refuse") else round(rng.uniform(0.74, 0.96), 2),
        answer=text if outcome == "answer" else "",
        reason=reason,
        rules=rng.choice(RULES[outcome]),
        sql="",
        parsed={},
        reply=reply,
        pending_slots=["period"] if outcome == "clarify" else [],
        escalation={"status": esc_status} if esc_status else None,
        escalation_status=esc_status,
        kb_item_id=kb,
        llm_used=not degraded,
        degraded=degraded,
        model="qwen3.6-35b-a3b",
        elapsed_ms=round(elapsed, 1),
        rating=rating,
        feedback="",
        created_at=when,
    )


def forced_waiting(rng: random.Random, org_id: uuid.UUID, project_id: uuid.UUID, now: datetime) -> list[AgentRun]:
    """Escalations still waiting: one of them overdue, so the dashboard shows what needs attention."""
    out = []
    for hours, status, q in (
        (52, "open", QUESTIONS["escalate"][0]),
        (9, "taken", QUESTIONS["escalate"][1]),
        (2, "open", QUESTIONS["escalate"][2]),
    ):
        run = make_run(rng, org_id, project_id, now - timedelta(hours=hours), 0, 30)
        run.outcome, run.escalation_status, run.question = "escalate", status, q
        run.reason, run.escalation = "причинный вывод без А/Б-теста", {"status": status}
        run.level, run.kb_item_id, run.rating, run.degraded = "", None, 0, False
        run.reply = {
            "outcome": "escalate",
            "trace": [step("A1", "Приём запроса"), step("C7", "Решение об исходе", "warn", run.reason)],
        }
        out.append(run)
    return out


async def main(project_name: str | None, days: int) -> None:
    load_all_models()
    rng = random.Random(42)
    now = datetime.now(UTC)
    async with get_sessionmaker()() as db:
        for org in (await db.execute(select(Organization))).scalars():
            projects = [
                p
                for p in (await db.execute(select(Project).where(Project.org_id == org.id))).scalars()
                if not p.archived
            ]
            project = next((p for p in projects if project_name and project_name.lower() in p.name.lower()), None) or (
                projects[0] if projects else None
            )
            if project is None:
                continue
            await db.execute(
                delete(AgentRun).where(
                    AgentRun.project_id == project.id, AgentRun.conversation_id.like(f"{SEED_PREFIX}%")
                )
            )
            runs: list[AgentRun] = []
            for day in range(2 * days, 0, -1):  # two periods, so the trend has a previous period
                base = (now - timedelta(days=day)).replace(hour=8, minute=0, second=0, microsecond=0)
                weekday = base.weekday() < 5
                for _ in range(rng.randint(11, 18) if weekday else rng.randint(2, 5)):
                    when = base + timedelta(minutes=rng.randint(0, 600))
                    runs.append(make_run(rng, org.id, project.id, when, day, 2 * days))
            runs += forced_waiting(rng, org.id, project.id, now)
            db.add_all(runs)
            await db.commit()
            print(f"{org.name}: проект «{project.name}», синтетических запросов: {len(runs)} за {2 * days} дн.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="Iron Shells")
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    asyncio.run(main(a.project, a.days))
