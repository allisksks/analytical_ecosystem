"""Skill registry: every step of the agent is registered under the ID of the skill graph (homework 1).

The graph lives in ``docs/course/hw1/05-skill-graph.mmd``. ``tests/agent/test_skill_graph.py`` parses it and
fails when a skill has no implementation, an implementation has no skill, or names drift apart. The trace of
every run and the agent passport use the same IDs, so the user, the journal and the documentation speak one
language.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypeVar

Kind = Literal["automation", "cognitive"]
F = TypeVar("F", bound=Callable[..., Any])

GRAPH_PATH = Path(__file__).resolve().parents[4] / "docs" / "course" / "hw1" / "05-skill-graph.mmd"


@dataclass(frozen=True)
class Skill:
    id: str
    area: str
    name: str
    kind: Kind
    executor: str  # what really does the work: code, model, model+code, human-in-the-loop
    tools: tuple[str, ...] = ()
    human: str = ""


AREAS = {
    "A": "Понимание запроса",
    "B": "Подготовка расчёта",
    "C": "Расчёт и самопроверка",
    "D": "Ответ и фиксация знаний",
    "E": "Взаимодействие с человеком",
    "F": "Улучшение контура",
}

_SPECS: list[tuple[str, str, Kind, str, tuple[str, ...], str]] = [
    ("A1", "Приём запроса и контекста автора", "automation", "код", ("API агента", "права автора"), ""),
    ("A2", "Классификация намерения", "cognitive", "модель + правила-предохранители", ("LLM, JSON по схеме",), ""),
    ("A3", "Извлечение параметров", "cognitive", "модель, без неё — разбор правилами", ("LLM, JSON по схеме",), ""),
    ("A4", "Сопоставление с семантическим слоем", "automation", "код", ("семантический слой",), ""),
    ("A5", "Поиск готового ответа", "automation", "код", ("база знаний",), ""),
    ("A6", "Оценка полноты постановки", "cognitive", "правила", ("правила маршрутизации",), ""),
    ("A7", "Формулирование уточняющего вопроса", "cognitive", "код по шаблону вопроса", (), "отвечает заказчик"),
    ("A8", "Обработка ответа на уточнение", "cognitive", "модель + память диалога", ("память диалога",), ""),
    ("A9", "Эхо-постановка", "cognitive", "код", (), "заказчик может поправить"),
    ("B1", "Выбор шаблона запроса", "automation", "код", ("индекс шаблонов",), ""),
    ("B2", "Учёт особенностей данных", "cognitive", "правила по журналу особенностей", ("журнал особенностей",), ""),
    ("B3", "Подстановка параметров в шаблон", "automation", "код", ("шаблоны запросов",), ""),
    ("B4", "Генерация SQL без шаблона", "cognitive", "модель, три варианта", ("LLM", "голден-сет"), ""),
    ("B5", "Проверка защитой запросов", "automation", "код", ("сервис запросов",), ""),
    ("B6", "Пробный запуск на срезе", "automation", "код", ("сервис запросов",), ""),
    ("B7", "Диагностика и исправление SQL", "cognitive", "модель, не более двух попыток", ("LLM",), ""),
    ("C1", "Полный запуск расчёта", "automation", "код", ("сервис запросов",), ""),
    ("C2", "Проверка масштаба результата", "automation", "код", (), ""),
    ("C3", "Методологическая самопроверка", "cognitive", "правила MET и Q", ("свод правил",), ""),
    ("C4", "Проверка эксперимента на SRM", "automation", "код", ("шаблон ab_srm",), ""),
    ("C5", "Сверка источников данных", "automation", "код", ("шаблон tracking_health",), ""),
    ("C6", "Оценка уверенности", "cognitive", "правила", (), ""),
    ("C7", "Решение об исходе", "cognitive", "правила автономности", (), ""),
    ("D1", "Формирование ответа", "cognitive", "модель + проверка цифр кодом", ("LLM",), ""),
    ("D2", "Визуализация результата", "automation", "код", ("спецификация графика",), ""),
    ("D3", "Публикация ответа", "automation", "код", ("API агента", "n8n / Telegram"), ""),
    ("D4", "Запись в базу знаний", "automation", "код", ("база знаний",), ""),
    ("D5", "Запись трассы", "automation", "код", ("журнал агента",), ""),
    ("E1", "Подготовка пакета эскалации", "cognitive", "код", (), "пакет получает аналитик-оператор"),
    ("E2", "Маршрутизация эскалации", "automation", "код", ("очередь эскалаций",), "аналитик проекта"),
    ("E3", "Отказ с альтернативой", "cognitive", "правила", (), ""),
    ("E4", "Сбор оценки ответа", "automation", "код", ("журнал агента",), "оценивает заказчик"),
    ("E5", "Обработка подвопроса", "cognitive", "модель + память диалога", ("память диалога",), ""),
    ("F1", "Анализ журнала ошибок и эскалаций", "cognitive", "код", ("журнал агента",), ""),
    ("F2", "Предложение шаблона или правила", "cognitive", "модель", ("LLM",), "публикует аналитик"),
    ("F3", "Регрессионный экзамен", "automation", "код", ("27 проверочных запросов", "голден-сет"), ""),
]

SKILLS: dict[str, Skill] = {
    sid: Skill(sid, AREAS[sid[0]], name, kind, executor, tools, human)
    for sid, name, kind, executor, tools, human in _SPECS
}

# skill id -> implementing callable (filled by the @implements decorator)
IMPLEMENTATIONS: dict[str, Callable[..., Any]] = {}


def implements(skill_id: str) -> Callable[[F], F]:
    if skill_id not in SKILLS:
        raise KeyError(f"неизвестный навык {skill_id}")

    def wrap(fn: F) -> F:
        if skill_id in IMPLEMENTATIONS:
            raise ValueError(f"навык {skill_id} реализован дважды")
        IMPLEMENTATIONS[skill_id] = fn
        fn.skill_id = skill_id  # type: ignore[attr-defined]
        return fn

    return wrap


def parse_graph(path: Path = GRAPH_PATH) -> dict[str, tuple[str, str, str]]:
    """{skill id: (area, name, kind)} from the Mermaid skill graph."""
    out: dict[str, tuple[str, str, str]] = {}
    area = ""
    for ln in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r'^subgraph \w+\["(.+)"\]', ln)
        if m:
            area = m.group(1)
            continue
        m = re.match(r'^(\w+)\["<b>(.+?)</b>.*Тип: \S+ (\w+) Skill', ln)
        if m:
            out[m.group(1)] = (area, m.group(2), m.group(3).lower())
    return out
