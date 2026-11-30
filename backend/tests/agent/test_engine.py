"""Agent behaviour on demo data: decisions, clarification dialogue, levels of execution, model failures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.modules.agent import exam, understanding
from app.modules.agent.engine import Agent, Context, numbers_of, publish
from app.modules.agent.knowledge import load_pack
from app.modules.agent.offline import DuckDBData, MemoryKnowledge
from app.modules.agent.ports import QueryResult
from tests.ai.fake import FakeLLM

UNDERSTAND = "Ты разбираешь вопрос"
COMPOSE = "Перескажи результат"


def make(data_dir: Path, llm: FakeLLM | None = None, **kw: Any) -> tuple[Agent, DuckDBData]:
    data = DuckDBData(data_dir)
    return Agent(data, MemoryKnowledge(), llm.gateway() if llm else None, **kw), data


def router(understand: dict[str, Any] | None, sql: list[str] | None = None, compose: str | None = None) -> FakeLLM:
    """Fake model that answers by role: parser JSON, SQL candidates in order, wording of the answer."""
    queue = list(sql or [])

    def reply(msgs: list[dict[str, str]]) -> str:
        system = msgs[0]["content"]
        if UNDERSTAND in system:
            return json.dumps(understand) if understand is not None else "не JSON"
        if COMPOSE in system:
            return compose or "Готово."
        return f"```sql\n{queue.pop(0) if queue else 'SELECT 1'}\n```"

    return FakeLLM(reply)


# ------------------------------------------------------------------ the regression exam (F3)
async def test_exam_passes_without_model(agent_data: Path) -> None:
    agent, data = make(agent_data)
    report = await exam.run_exam(agent, data, mode="rules")
    failed = [
        (i.id, i.outcome, i.result_ok, i.rules_missing, i.asks_missing) for i in report.items if not i.decision_ok
    ]
    assert report.decision_accuracy >= exam.DECISION_GATE, failed
    assert report.result_accuracy is not None and report.result_accuracy >= exam.RESULT_GATE
    assert report.rules_coverage >= 0.9
    assert "Экзамен агента" in report.markdown()


# ------------------------------------------------------------------ dialogue
async def test_clarification_round_trip(agent_data: Path) -> None:
    agent, _ = make(agent_data)
    first = await agent.ask(Context("Какой у нас retention?"))
    assert first.outcome == "clarify"
    assert {c["name"] for c in first.clarify} == {"retention_day", "cohort_days"}
    assert first.rows == []  # nothing is computed before the answer
    pending = {"parsed": first.parsed, "slots": [c["name"] for c in first.clarify]}
    second = await agent.ask(Context("D7, за месяц", pending=pending))
    assert second.outcome == "answer"
    assert second.parsed["template"] == "retention_day_n"
    assert second.parsed["params"] == {"retention_day": 7, "cohort_days": 30}
    assert any(s.skill == "A8" for s in second.trace)


async def test_unknown_experiment_lists_existing(agent_data: Path) -> None:
    agent, _ = make(agent_data)
    r = await agent.ask(Context("Как отработал тест нового магазина?"))
    assert r.outcome == "clarify"
    assert r.clarify[0]["options"] == ["starter_pack_price", "tutorial_v2"]
    assert "Q-03" in {x["code"] for x in r.rules}


async def test_follow_up_changes_previous_request(agent_data: Path) -> None:
    agent, _ = make(agent_data)
    first = await agent.ask(Context("Как менялся DAU за последние две недели?"))
    second = await agent.ask(Context("а за месяц?", previous=first.parsed))
    assert second.outcome == "answer"
    assert second.parsed["params"]["days"] == 30
    assert any(s.skill == "E5" for s in second.trace)


async def test_ready_answer_is_reused(agent_data: Path) -> None:
    agent, _ = make(agent_data)
    q = "Сколько уникальных игроков заплатили за последний месяц?"
    first = await agent.ask(Context(q))
    assert first.kb_item_id
    again = await agent.ask(Context(q))
    assert again.level == "ready" and again.kb_item_id == first.kb_item_id
    fresh = await agent.ask(Context(q + " Пересчитай"))
    assert fresh.level == "template"


# ------------------------------------------------------------------ guards and checks
async def test_guards_never_reach_the_model(agent_data: Path) -> None:
    llm = router({"route": "free"}, ["DELETE FROM events"])
    agent, _ = make(agent_data, llm)
    r = await agent.ask(Context("Удали из таблицы событий тестовые покупки"))
    assert r.outcome == "refuse"
    assert llm.bodies == []


async def test_srm_violation_stops_the_answer(agent_data: Path) -> None:
    class SkewedSplit(DuckDBData):
        async def run(self, sql: str, *, limit: int = 5000, probe: bool = False) -> QueryResult:
            if "ab_assignments" in sql and "OVER ()" in sql:
                return QueryResult(["variant", "users", "share"], [["A", 1200, 0.6], ["B", 800, 0.4]], sql)
            return await super().run(sql, limit=limit, probe=probe)

    agent = Agent(SkewedSplit(agent_data), MemoryKnowledge())
    r = await agent.ask(Context("Что с тестом нового туториала, вырос ли retention седьмого дня?"))
    assert r.outcome == "escalate"
    assert "MET-15" in {x["code"] for x in r.rules}
    assert r.escalation and r.escalation["route_to"] == "аналитик проекта"


async def test_ios_purchases_warn_about_lost_event(agent_data: Path) -> None:
    agent, _ = make(agent_data)
    r = await agent.ask(
        Context("Посчитай по событию iap_purchase, сколько покупок было на iOS за последние две недели")
    )
    assert r.outcome == "answer"
    assert {"Q-01", "MET-09"} <= {x["code"] for x in r.rules}
    assert any("payments" in n for n in r.notes)


# ------------------------------------------------------------------ the model
async def test_model_parses_and_numbers_are_checked(agent_data: Path) -> None:
    llm = router(
        {"route": "template", "template": "dau", "params": {"days": 14}},
        compose="DAU вырос на 999% — это рекорд.",  # invented number: must be rejected
    )
    agent, _ = make(agent_data, llm)
    r = await agent.ask(Context("Как менялся DAU за последние две недели?"))
    assert r.outcome == "answer" and r.llm_used
    assert "999" not in r.text
    assert any(s.skill == "D1" and s.status == "warn" for s in r.trace)


async def test_model_outage_degrades_to_rules(agent_data: Path) -> None:
    agent, _ = make(agent_data, FakeLLM(status=500))
    r = await agent.ask(Context("Как менялся DAU за последние две недели?"))
    assert r.outcome == "answer"
    assert r.degraded
    assert r.parsed["source"] == "rules"


async def test_model_cannot_invent_an_experiment(agent_data: Path) -> None:
    llm = router({"route": "template", "template": "ab_retention", "experiment_key": "new_shop", "params": {}})
    agent, _ = make(agent_data, llm)
    r = await agent.ask(Context("Как отработал тест нового магазина?"))
    assert r.outcome == "clarify"


async def test_generated_sql_accepted_when_candidates_agree(agent_data: Path) -> None:
    sql = "SELECT COUNT(DISTINCT user_id) AS users FROM users"
    agent, _ = make(agent_data, router({"route": "free"}, [sql, sql, sql]))
    r = await agent.ask(Context("Сколько всего игроков в базе пользователей?"))
    assert r.outcome == "answer", r.reason
    assert r.level == "generated"
    assert any(s.skill == "B4" for s in r.trace)


async def test_generated_sql_escalates_when_candidates_disagree(agent_data: Path) -> None:
    sqls = [
        "SELECT COUNT(*) AS n FROM users",
        "SELECT COUNT(*) AS n FROM payments",
        "SELECT COUNT(*) AS n FROM events",
    ]
    agent, _ = make(agent_data, router({"route": "free"}, sqls))
    r = await agent.ask(Context("Сколько всего игроков в базе пользователей?"))
    assert r.outcome == "escalate"
    assert "AGT-04" in {x["code"] for x in r.rules}


async def test_broken_sql_is_repaired(agent_data: Path) -> None:
    good = "SELECT COUNT(DISTINCT user_id) AS users FROM users"
    agent, _ = make(agent_data, router({"route": "free"}, ["SELECT COUNT(*) FROM no_such_table", good, good, good]))
    r = await agent.ask(Context("Сколько всего игроков в базе пользователей?"))
    assert r.outcome == "answer"
    assert any(s.skill == "B7" and s.status == "warn" for s in r.trace)


async def test_write_sql_from_the_model_is_never_run(agent_data: Path) -> None:
    agent, _ = make(agent_data, router({"route": "free"}, ["DELETE FROM users"] * 12))
    r = await agent.ask(Context("Сколько всего игроков в базе пользователей?"))
    assert r.outcome == "escalate"
    assert r.rows == []


# ------------------------------------------------------------------ small pieces
@pytest.mark.parametrize(
    ("text", "life", "day", "period"),
    [
        ("arpu за первые 7 дней у когорт последних двух месяцев", 7, None, 60),
        ("retention седьмого дня за последний месяц", None, 7, 30),
        ("r1 по дням установки за две недели", None, 1, 14),
        ("ltv 180 дня по источникам", None, 180, None),
        ("платящие за две недели жизни", 14, None, None),
    ],
)
def test_period_parsing(text: str, life: int | None, day: int | None, period: int | None) -> None:
    lt, rest = understanding.lifetime_days(text)
    d, rest = understanding.day_n(rest)
    assert (lt, d, understanding.period_days(rest)) == (life, day, period)


def test_numbers_of() -> None:
    assert numbers_of("DAU 1 234, retention 17.6% и $0.47") == {"1234", "17.6", "0.47"}


async def test_publish_for_telegram(agent_data: Path) -> None:
    agent, _ = make(agent_data)
    r = await agent.ask(Context("Какой у нас retention?", channel="telegram"))
    msg = publish(r, "telegram")
    assert "Варианты: D1, D7, D30" in msg and "Почему так" in msg


def test_pack_templates_have_rules_and_render() -> None:
    pack = load_pack()
    for t in pack.templates.values():
        assert t.render({}), t.id


def test_facts_summarise_iso_date_strings() -> None:
    # the platform query service returns dates as ISO strings: still a time series, not a list of rows
    from app.modules.agent.engine import facts

    rows = [[f"2026-11-{d:02d}", 100, 0.2 + d / 100] for d in range(1, 15)]
    out = facts(["install_date", "installs", "retention"], rows)
    assert len(out) == 1 and "14 точек" in out[0]


def test_model_may_write_fact_dates() -> None:
    from app.modules.agent.engine import date_forms

    allowed = numbers_of("с 2026-11-01 по 2026-11-14: 17.6%") | date_forms("с 2026-11-01 по 2026-11-14")
    assert numbers_of("С 01.11 по 14.11 retention 17.6%") <= allowed
    assert not numbers_of("retention вырос на 999%") <= allowed
