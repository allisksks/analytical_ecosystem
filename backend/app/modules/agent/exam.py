"""Regression exam of the agent (skill F3).

Runs the 27 request cases of ``starter_kit/agent/request_cases.yaml`` through the whole agent and checks:
* decision — the outcome (answer / clarify / escalate / refuse) matches the expected one;
* result — for answers, the numbers equal the reference template or SQL run on the same data;
* rules — every rule code the case requires is named in the reply;
* clarification — the agent asks about every slot the case requires.
Gate before the demo: decision accuracy ≥ 90%, result accuracy ≥ 85%.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from app.modules.agent.engine import Agent, AgentReply, Context
from app.modules.agent.knowledge import load_pack
from app.modules.agent.ports import DataPort
from app.modules.agent.skills import implements
from app.modules.ai import exam as sql_exam

MUST_ASK = {
    "день удержания": {"retention_day"},
    "период когорт": {"cohort_days", "period", "days"},
    "конверсия во что": {"conversion_target"},
    "период": {"period", "days", "cohort_days"},
    "ключ эксперимента": {"experiment_key"},
    "период сравнения": {"period"},
    "игра или платформа": {"platform"},
}
DECISION_GATE = 0.9
RESULT_GATE = 0.85


@dataclass
class CaseResult:
    id: str
    question: str
    expected: str
    outcome: str
    decision_ok: bool
    result_ok: bool | None = None
    rules_missing: list[str] = field(default_factory=list)
    asks_missing: list[str] = field(default_factory=list)
    level: str | None = None
    confidence: float | None = None
    text: str = ""
    error: str = ""


@dataclass
class AgentExamReport:
    total: int
    decision_accuracy: float
    result_accuracy: float | None
    rules_coverage: float
    passed: bool
    mode: str
    items: list[CaseResult]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def markdown(self) -> str:
        res = f"{self.result_accuracy:.0%}" if self.result_accuracy is not None else "—"
        lines = [
            f"# Экзамен агента: решения {self.decision_accuracy:.0%}, цифры {res}, правила {self.rules_coverage:.0%} "
            f"— {'сдан' if self.passed else 'не сдан'}",
            f"Режим: {self.mode}. Пороги: решения ≥ {DECISION_GATE:.0%}, цифры ≥ {RESULT_GATE:.0%}.",
            "",
            "| # | Запрос | Ожидалось | Агент | Цифры | Уровень | Уверенность | Замечания |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for i, it in enumerate(self.items, 1):
            notes = "; ".join(
                x
                for x in [
                    ("нет правил " + ", ".join(it.rules_missing)) if it.rules_missing else "",
                    ("не спросил " + ", ".join(it.asks_missing)) if it.asks_missing else "",
                    it.error,
                ]
                if x
            )
            mark = "—" if it.result_ok is None else ("✅" if it.result_ok else "❌")
            lines.append(
                f"| {i} | {it.question} | {it.expected} | {'✅' if it.decision_ok else '❌'} {it.outcome} | {mark} | "
                f"{it.level or '—'} | {it.confidence if it.confidence is not None else '—'} | {notes} |"
            )
        return "\n".join(lines)


async def _reference(data: DataPort, case: dict[str, Any]) -> list[tuple[Any, ...]] | None:
    pack = load_pack()
    if "template" in case:
        sql = pack.templates[case["template"]].render(case.get("params", {}))
    elif "sql" in case:
        sql = case["sql"]
    else:
        return None
    res = await data.run(sql)
    return [tuple(r) for r in res.rows]


def _same(expected: list[tuple[Any, ...]], reply: AgentReply, top: bool) -> bool:
    got = [tuple(r) for r in reply.rows]
    if sql_exam.same_result(expected, got, ordered=top, top=top):
        return True
    # C2 drops trailing cohorts whose data is not loaded yet: the rest must match exactly
    return 0 < len(got) < len(expected) and sql_exam.same_result(expected[: len(got)], got, ordered=True)


@implements("F3")
async def run_exam(agent: Agent, data: DataPort, *, mode: str = "") -> AgentExamReport:
    pack = load_pack()
    items: list[CaseResult] = []
    for case in pack.cases:
        it = CaseResult(case["id"], case["question"], case["expected"], "error", False)
        try:
            reply = await agent.ask(
                Context(case["question"], role=case.get("role", ""), channel="exam", use_cache=False)
            )
        except Exception as exc:
            it.error = f"{type(exc).__name__}: {exc}"[:300]
            items.append(it)
            continue
        it.outcome, it.level, it.confidence, it.text = reply.outcome, reply.level, reply.confidence, reply.text[:300]
        it.decision_ok = reply.outcome == case["expected"]
        codes = {r["code"] for r in reply.rules}
        it.rules_missing = [r for r in case.get("rules", []) if r not in codes]
        asked = {c["name"] for c in reply.clarify}
        it.asks_missing = [m for m in case.get("must_ask", []) if not (MUST_ASK.get(m, {m}) & asked)]
        if case["expected"] == "answer" and reply.outcome == "answer":
            ref = await _reference(data, case)
            if ref is not None:
                low = (case.get("sql") or "").lower()
                it.result_ok = _same(ref, reply, top="order by" in low and "limit" in low)
        elif case["expected"] == "answer":
            it.result_ok = False
        items.append(it)
    answers = [i for i in items if i.result_ok is not None]
    decision = sum(i.decision_ok for i in items) / len(items)
    result = sum(bool(i.result_ok) for i in answers) / len(answers) if answers else None
    need = sum(len(c.get("rules", [])) for c in pack.cases)
    missing = sum(len(i.rules_missing) for i in items)
    rules = (need - missing) / need if need else 1.0
    passed = decision >= DECISION_GATE and (result is None or result >= RESULT_GATE)
    return AgentExamReport(len(items), decision, result, rules, passed, mode, items)
