"""Agent passport: what the agent can do, with what tools, under which rules and limits of autonomy.

Generated from the code (skill registry, knowledge pack, engine constants), so it cannot drift from the
implementation. ``scripts/agent_exam.py --passport`` writes it to ``docs/course/hw2/agent-passport.md``.
"""

from __future__ import annotations

from typing import Any

# importing the modules registers every skill implementation
from app.modules.agent import engine, platform, understanding  # noqa: F401
from app.modules.agent import exam as agent_exam  # noqa: F401
from app.modules.agent.knowledge import AGENT_RULES, load_pack
from app.modules.agent.skills import AREAS, IMPLEMENTATIONS, SKILLS


def _where(skill_id: str) -> str:
    fn = IMPLEMENTATIONS.get(skill_id)
    if fn is None:
        return ""
    return f"{fn.__module__.removeprefix('app.modules.agent.')}.{fn.__qualname__}"


def passport() -> dict[str, Any]:
    pack = load_pack()
    return {
        "name": "ИИ-агент обработки аналитических запросов продуктовой команды",
        "goal": "Отвечать на типовые вопросы к данным игры без аналитика, сложные — передавать аналитику с контекстом",
        "channels": ["веб-чат платформы", "почта через n8n (дайджесты и эскалации)", "API"],
        "autonomy": {
            "threshold": 0.7,
            "levels": {
                k: {"name": engine.LEVEL_NAMES[k], "base_confidence": v} for k, v in engine.LEVEL_CONFIDENCE.items()
            },
            "outcomes": {
                "answer": "уверенность не ниже порога, все проверки пройдены",
                "clarify": "в вопросе нет обязательного параметра (A6)",
                "escalate": "причинный вывод, исследование, нарушение SRM, низкая уверенность, расхождение вариантов SQL",
                "refuse": "запись в данные, персональные данные, метрики, которых нет в данных",
            },
            "limits": {
                "sql_repairs": engine.MAX_REPAIRS,
                "sql_candidates": engine.CANDIDATES,
                "srm_p_value": engine.SRM_P,
                "tracking_min_share": engine.TRACKING_MIN_SHARE,
                "rows_in_reply": engine.MAX_ROWS_IN_REPLY,
            },
            "never": [
                "изменять данные (только SELECT через защиту запросов)",
                "видеть больше, чем автор вопроса (правила данных проекта применяются к каждому запросу)",
                "заявлять причину или статистическую значимость",
                "подбирать похожий эксперимент вместо названного",
            ],
        },
        "areas": AREAS,
        "skills": [
            {
                "id": s.id,
                "area": s.area,
                "name": s.name,
                "kind": s.kind,
                "executor": s.executor,
                "tools": list(s.tools),
                "human": s.human,
                "implementation": _where(s.id),
            }
            for s in SKILLS.values()
        ],
        "rules": {**pack.rules, **AGENT_RULES},
        "templates": [
            {"id": t.id, "summary": t.summary, "required": list(t.required)} for t in pack.templates.values()
        ],
        "metrics": len(pack.metrics),
        "golden_pairs": len(pack.golden),
        "request_cases": len(pack.cases),
    }


def markdown() -> str:
    p = passport()
    a = p["autonomy"]
    lines = [
        f"# Паспорт агента: {p['name']}",
        "",
        f"**Цель:** {p['goal']}",
        "",
        f"**Каналы:** {', '.join(p['channels'])}",
        "",
        "## Границы автономности",
        "",
        f"Порог уверенности: **{a['threshold']}**",
        "",
        "| Уровень расчёта | Базовая уверенность |",
        "|---|---|",
        *[f"| {v['name']} | {v['base_confidence']} |" for v in a["levels"].values()],
        "",
        "| Исход | Когда |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in a["outcomes"].items()],
        "",
        "Агент никогда не:",
        *[f"- {x}" for x in a["never"]],
        "",
        "## Навыки и где они реализованы",
        "",
        "| ID | Навык | Тип | Исполнитель | Человек | Код |",
        "|---|---|---|---|---|---|",
        *[
            f"| {s['id']} | {s['name']} | {s['kind']} | {s['executor']} | {s['human'] or '—'} | `{s['implementation']}` |"
            for s in p["skills"]
        ],
        "",
        "## Одобренные шаблоны",
        "",
        "| Шаблон | Что считает | Обязательные параметры |",
        "|---|---|---|",
        *[f"| `{t['id']}` | {t['summary']} | {', '.join(t['required']) or '—'} |" for t in p["templates"]],
        "",
        "## Правила",
        "",
        "| Код | Правило |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in sorted(p["rules"].items())],
        "",
    ]
    return "\n".join(lines)
