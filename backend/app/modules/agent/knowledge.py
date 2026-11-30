"""Agent knowledge pack: approved templates, rule codes, data quirks, games and metric catalog.

Everything here is data from ``starter_kit/agent`` and ``starter_kit/gaming``; the code only loads it. A new template
or a new rule is a file change reviewed by an analyst (skill F2), not a code change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.modules.ai import prompts

KIT_DIR = Path(__file__).resolve().parents[3] / "starter_kit"
PACK_DIR = KIT_DIR / "agent"

# parameters the agent must learn from the author: without them the question is incomplete (skill A6)
REQUIRED: dict[str, tuple[str, ...]] = {
    "retention_day_n": ("retention_day", "cohort_days"),
    "dau": ("days",),
    "sessions_per_user": ("days",),
    "tracking_health": ("days",),
    "payments_summary": ("days",),
    "iap_arpu": ("lifetime",),
    "ad_arpu": ("lifetime",),
    "ab_srm": ("experiment_key",),
    "ab_retention": ("experiment_key",),
    "ab_monetisation": ("experiment_key",),
}

# rules every answer of the template has to respect and name (skill C3)
TEMPLATE_RULES: dict[str, tuple[str, ...]] = {
    "retention_day_n": ("MET-01", "MET-02"),
    "dau": ("SQL-01", "SQL-06"),
    "sessions_per_user": ("SQL-02",),
    "iap_arpu": ("MET-02", "MET-03", "MET-09"),
    "ad_arpu": ("MET-02", "MET-03", "Q-07"),
    "levels_funnel": ("MET-03", "SQL-08"),
    "tutorial_funnel": ("MET-03", "Q-05"),
    "ua_roas": ("MET-02", "Q-10"),
    "ab_retention": ("MET-02", "MET-15"),
    "ab_monetisation": ("MET-02", "Q-04", "MET-15"),
    "ab_srm": ("MET-15",),
    "payments_summary": ("MET-09", "Q-02", "Q-08"),
    "tracking_health": ("Q-01",),
    "cohort_definition": ("MET-02",),
}

# plain-language notes the answer carries when the rule applies
RULE_NOTES: dict[str, str] = {
    "MET-01": "Retention дня N — возврат ровно в день N (определение из семантического слоя).",
    "MET-02": "Когорты, у которых день N ещё не наступил, исключены.",
    "MET-03": "В знаменателе вся когорта установок, включая игроков без событий.",
    "MET-09": "Выручка — собранные деньги по отчёту стора (payments), NET.",
    "Q-02": "Выручка указана NET, после комиссии стора.",
    "Q-04": "В ценовом тесте показаны и доля платящих, и ARPU: вывод по одному показателю неверен.",
    "Q-05": "Туториал проходит в день установки, воронка строится от когорты установок.",
    "Q-07": "Показы рекламы взяты из ad_revenue.impressions, а не из числа событий.",
    "Q-08": "Уникальные платящие посчитаны по payments через COUNT(DISTINCT), а не суммой дневных платящих.",
    "Q-10": "ROAS посчитан когортно по дате установки; органика без расходов исключена.",
    "MET-15": "Значимость агент не заявляет: её считает модуль экспериментов.",
    "MET-17": "Разложение показывает, где изменилось; причина — гипотеза, которую нужно проверить.",
    "SQL-01": "Фильтр по дате стоит в каждом чтении таблицы событий.",
    "SQL-02": "Фильтр по имени события стоит в каждом чтении таблицы событий.",
    "SQL-06": "Итоговый запрос отсортирован.",
    "SQL-08": "Параметры события читаются одним способом.",
}

# agent-level rules (not in the pack files): security and autonomy policy
AGENT_RULES: dict[str, str] = {
    "SEC-01": "Агенту разрешено только чтение данных (SELECT)",
    "SEC-02": "Персональные идентификаторы игроков не выгружаются",
    "AGT-01": "Причинный вывод из наблюдательных данных не делается без A/B-теста",
    "AGT-02": "Исследовательская задача без шаблона передаётся аналитику",
    "AGT-03": "Уверенность ниже порога — ответ не публикуется, вопрос уходит аналитику",
    "AGT-04": "Варианты сгенерированного SQL не сошлись между собой",
    "AGT-05": "Запрошенное окно больше истории данных",
    "AGT-06": "Модель и правила выбрали разные расчёты",
}


@dataclass(frozen=True)
class Template:
    id: str
    summary: str
    keywords: tuple[str, ...]
    tables: tuple[str, ...]
    defaults: dict[str, Any]
    body: str

    @property
    def params(self) -> list[str]:
        return sorted(set(re.findall(r"\{(\w+)\}", self.body)))

    @property
    def required(self) -> tuple[str, ...]:
        return REQUIRED.get(self.id, ())

    @property
    def rules(self) -> tuple[str, ...]:
        return TEMPLATE_RULES.get(self.id, ())

    def render(self, params: dict[str, Any]) -> str:
        values = {**self.defaults, **params}
        missing = set(self.params) - set(values)
        if missing:
            raise ValueError(f"нет значений параметров: {sorted(missing)}")
        return self.body.format(**values)


@dataclass(frozen=True)
class Game:
    id: str
    title: str
    aliases: tuple[str, ...]
    features: tuple[str, ...]
    experiments: tuple[str, ...]


@dataclass(frozen=True)
class MetricInfo:
    key: str
    name: str
    description: str
    table: str
    time_column: str
    expression: str
    filters: str = ""
    maturity_days: int = 0
    default_dimensions: tuple[str, ...] = ()
    format: str = "number"


@dataclass
class Pack:
    dialect: str
    templates: dict[str, Template]
    rules: dict[str, str]  # code -> title
    games: dict[str, Game]
    experiment_aliases: dict[str, tuple[str, ...]]
    metrics: dict[str, MetricInfo]
    dimensions: dict[str, str]  # key -> column
    golden: list[prompts.GoldenPair] = field(default_factory=list)
    cases: list[dict[str, Any]] = field(default_factory=list)

    def rule_title(self, code: str) -> str:
        return self.rules.get(code) or AGENT_RULES.get(code, code)

    def game_by_text(self, text: str) -> Game | None:
        low = text.lower()
        for g in self.games.values():
            if any(a in low for a in g.aliases):
                return g
        return None


def _rules() -> dict[str, str]:
    text = (
        (PACK_DIR / "pitfalls.md").read_text(encoding="utf-8")
        + "\n"
        + (PACK_DIR / "data_quirks.md").read_text(encoding="utf-8")
    )
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^#{2,3} ((?:SQL|MET|Q)-\d+)\. (.+)$", text, re.M)}


@lru_cache(maxsize=1)
def load_pack() -> Pack:
    index = yaml.safe_load((PACK_DIR / "query_templates" / "_index.yaml").read_text(encoding="utf-8"))
    templates = {
        t["id"]: Template(
            id=t["id"],
            summary=t["summary"],
            keywords=tuple(t.get("keywords", [])),
            tables=tuple(t.get("tables", [])),
            defaults=dict(t.get("defaults", {})),
            body=(PACK_DIR / "query_templates" / t["file"]).read_text(encoding="utf-8"),
        )
        for t in index["templates"]
    }
    g = yaml.safe_load((PACK_DIR / "games.yaml").read_text(encoding="utf-8"))
    games = {
        x["id"]: Game(
            x["id"],
            x["title"],
            tuple(a.lower() for a in x.get("aliases", [])),
            tuple(x.get("features", [])),
            tuple(x.get("experiments", [])),
        )
        for x in g["games"]
    }
    sem = yaml.safe_load((KIT_DIR / "gaming" / "metrics.yaml").read_text(encoding="utf-8"))
    metrics = {
        m["key"]: MetricInfo(
            key=m["key"],
            name=m["name"],
            description=m.get("description", ""),
            table=m["table"],
            time_column=m["time_column"],
            expression=m["expression"].strip(),
            filters=m.get("filters", ""),
            maturity_days=int(m.get("maturity_days", 0)),
            default_dimensions=tuple(m.get("default_dimensions", [])),
            format=m.get("format", "number"),
        )
        for m in sem["metrics"]
    }
    cases = yaml.safe_load((PACK_DIR / "request_cases.yaml").read_text(encoding="utf-8"))["cases"]
    return Pack(
        dialect=index["dialect"],
        templates=templates,
        rules=_rules(),
        games=games,
        experiment_aliases={k: tuple(v) for k, v in g.get("experiment_aliases", {}).items()},
        metrics=metrics,
        dimensions={d["key"]: d["column"] for d in sem["dimensions"]},
        golden=prompts.load_golden(),
        cases=cases,
    )
