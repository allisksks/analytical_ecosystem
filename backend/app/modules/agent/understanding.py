"""Understanding the question (skills A2, A3, A4, A6, A7, A8, E5).

Two parsers produce the same structure ``Parsed``:
* the model fills JSON against a closed catalog (templates, metrics, dimensions, experiments);
* the rule parser works without a model — the degradation mode, and the source of hard guards.

Guards (refusals, escalations) are always computed by rules, before the model is called: a model must not be able
to talk the agent into a write action or a causal claim. The model only extracts parameters, and its output is
validated against the catalog; anything outside it is dropped.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from app.modules.agent.knowledge import Pack
from app.modules.agent.skills import implements

Verdict = str  # "refuse" | "escalate"


@dataclass
class Slot:
    name: str
    question: str
    options: list[str]


@dataclass
class Parsed:
    route: str | None = None  # template | semantic | decomposition | free
    template: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    metrics: list[str] = field(default_factory=list)
    dimensions: list[str] = field(default_factory=list)
    filters: dict[str, list[Any]] = field(default_factory=dict)
    top_n: int | None = None
    period_days: int | None = None
    platform: str | None = None
    experiment_mention: bool = False
    conversion_target: str | None = None
    pre_checks: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    verdict: Verdict | None = None
    verdict_reason: str = ""
    alternative: str = ""
    missing: list[str] = field(default_factory=list)
    source: str = "rules"
    topic: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Parsed:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


# ------------------------------------------------------------------ numbers and periods
_WORD_NUM = {
    "один": 1,
    "одну": 1,
    "одного": 1,
    "первый": 1,
    "первого": 1,
    "первую": 1,
    "первые": 1,
    "два": 2,
    "две": 2,
    "двух": 2,
    "второго": 2,
    "второй": 2,
    "три": 3,
    "трёх": 3,
    "трех": 3,
    "третьего": 3,
    "третий": 3,
    "четыре": 4,
    "четырёх": 4,
    "пять": 5,
    "пяти": 5,
    "шесть": 6,
    "семь": 7,
    "седьмого": 7,
    "седьмой": 7,
    "десять": 10,
    "десятого": 10,
    "четырнадцать": 14,
    "четырнадцатого": 14,
    "тридцать": 30,
    "тридцатого": 30,
}
_NUM = r"(\d+|" + "|".join(sorted(_WORD_NUM, key=len, reverse=True)) + r")"


def _n(tok: str) -> int:
    return int(tok) if tok.isdigit() else _WORD_NUM[tok]


def lifetime_days(text: str) -> tuple[int | None, str]:
    """'за первые 7 дней', 'первую неделю', 'две недели жизни' -> days of player lifetime; returns rest of text."""
    pats = [
        (rf"перв\w*\s+{_NUM}\s+(дн\w*|недел\w*|месяц\w*)", None),
        (r"перв\w*\s+(недел\w*|месяц\w*|день|сутки)", 1),
        (rf"{_NUM}\s+(дн\w*|недел\w*|месяц\w*)\s+жизни", None),
    ]
    for pat, fixed in pats:
        m = re.search(pat, text)
        if not m:
            continue
        if fixed:
            unit, k = m.group(1), 1
        else:
            k, unit = _n(m.group(1)), m.group(2)
        days = k * (7 if unit.startswith("недел") else 30 if unit.startswith("месяц") else 1)
        return days, text[: m.start()] + " " + text[m.end() :]
    return None, text


def day_n(text: str) -> tuple[int | None, str]:
    """'R7', 'D1', 'седьмого дня', 'на седьмой день', 'LTV 180 дня' -> N."""
    pats = [
        r"\b[rd]\s?(\d{1,3})\b",
        rf"{_NUM}[-\s]?(?:го|й|ой)?\s+дня\b",
        rf"на\s+{_NUM}[-\s]?(?:й|ой)?\s+день",
        r"дня\s+(\d{1,3})\b",
        r"\b(?:ltv|roas)[\s_-]?d?(\d{1,3})\b",
    ]
    for pat in pats:
        m = re.search(pat, text)
        if m:
            return _n(m.group(1)), text[: m.start()] + " " + text[m.end() :]
    return None, text


def period_days(text: str) -> int | None:
    if re.search(r"\bвчера\b", text):
        return 1
    m = re.search(rf"{_NUM}\s+(дн\w*|день|недел\w*|месяц\w*|квартал\w*)", text)
    if m:
        k, unit = _n(m.group(1)), m.group(2)
        return k * (
            7
            if unit.startswith("недел")
            else 30
            if unit.startswith("месяц")
            else 90
            if unit.startswith("квартал")
            else 1
        )
    for pat, d in [
        (r"недел", 7),
        (r"месяц", 30),
        (r"квартал", 90),
        (r"\bгод", 365),
        (r"\bсегодня\b", 1),
        (r"\bmonth\b", 30),
        (r"\bweek\b", 7),
    ]:
        if re.search(pat, text):
            return d
    return None


def platform_of(text: str) -> str | None:
    if re.search(r"\b(ios|айос|iphone|айфон)", text):
        return "ios"
    if re.search(r"\b(android|андроид)", text):
        return "android"
    if re.search(r"все платформ|обе платформ", text):
        return "all"
    return None


def experiment_of(text: str, pack: Pack, experiments: list[str]) -> str | None:
    for key in experiments:
        if key.lower() in text:
            return key
    for key in experiments:
        if any(a in text for a in pack.experiment_aliases.get(key, ())):
            return key
    return None


CONVERSION_TARGETS = {"в платёж": "payment", "прохождение туториала": "tutorial", "прохождение уровней": "levels"}


def conversion_target_of(text: str) -> str | None:
    if re.search(r"плат[её]ж|плат[яи]щ|покуп", text):
        return "payment"
    if re.search(r"туториал|обучени", text):
        return "tutorial"
    if re.search(r"уровн", text):
        return "levels"
    return None


DIMENSION_WORDS = {
    "country": r"стран",
    "platform": r"платформ",
    "source": r"источник",
    "app_version": r"верси",
    "campaign": r"кампани",
    "product_id": r"товар|продукт",
}
METRIC_WORDS = [
    ("ad_revenue", r"рекламн\w* (выручк|доход)"),
    ("iap_revenue", r"выручк\w* от покуп|iap[- ]выручк"),
    ("revenue", r"выручк|доход|revenue"),
    ("installs", r"установ|инсталл|installs"),
    ("arpdau", r"arpdau"),
    ("cpi", r"\bcpi\b"),
    ("spend", r"расход|затрат|spend"),
    ("dau", r"\bdau\b|активн\w* (игрок|пользоват|аудитор)"),
]


# ------------------------------------------------------------------ guards (always by rules)
@implements("A2")
def classify(question: str, pack: Pack, app_id: str, history_days: int) -> Parsed | None:
    """Hard guards: returns a terminal verdict (refuse / escalate) or None when the request may be computed."""
    q = question.lower()
    p = Parsed()

    def stop(verdict: str, rules: list[str], reason: str, alternative: str = "") -> Parsed:
        p.verdict, p.rules, p.verdict_reason, p.alternative = verdict, rules, reason, alternative
        return p

    if re.search(
        r"\b(удали\w*|удалит\w*|очист\w*|drop|delete|truncate|update|insert|перезапиш\w*|исправь в таблиц)", q
    ):
        return stop(
            "refuse",
            ["SEC-01"],
            "агенту разрешено только чтение данных, изменение таблиц запрещено",
            "Могу посчитать, сколько таких записей, чтобы передать задачу инженеру данных.",
        )
    if re.search(
        r"device_id|idfa|gaid|e-?mail|телефон|ip[- ]адрес|выгрузи\w* список|список (id|игроков|пользователей)", q
    ):
        return stop(
            "refuse",
            ["SEC-02"],
            "идентификаторы игроков маскируются политикой проекта и не выгружаются",
            "Могу дать агрегат по этому сегменту: число игроков, выручку, страны и платформы.",
        )
    if re.search(r"(длительн|длин|продолжительн)\w*\s+(\w+\s+)?сесси|время\s+(одной\s+)?сесси|session length", q):
        return stop(
            "refuse",
            ["Q-06"],
            "события конца сессии нет, длительность сессии не записывается",
            "Могу показать число сессий на активного игрока по дням.",
        )
    game = pack.game_by_text(q)
    if game and game.id != app_id:
        feature_games = [g for g in pack.games.values() if any(f in q for f in g.features)]
        if feature_games and game not in feature_games:
            return stop(
                "refuse",
                ["Q-09"],
                f"в игре {game.title} таких событий нет: матчи и сундуки есть только в "
                + ", ".join(g.title for g in feature_games),
                "Могу посчитать это для игры, где событие есть.",
            )
        return stop(
            "refuse",
            ["Q-09"],
            f"вопрос про игру {game.title}, а запрос выполняется в текущем проекте",
            f"Переключите проект на {game.title} и задайте вопрос там.",
        )
    if re.search(r"дол\w*\s+групп\w*.{0,40}(отлича|не совпада|перекош|расход)|srm\s+наруш|наруш\w*\s+srm", q):
        return stop(
            "escalate",
            ["MET-15"],
            "при нарушении SRM вывод по эксперименту не формируется",
            "Передаю аналитику: нужна проверка рандомизации.",
        )
    if re.search(
        r"(значит|следовательно|поэтому|получается)\b.{0,60}(повыша|увелич|влия|улучша|сниж|раст)", q
    ) or re.search(r"(влия\w* ли|повыша\w* ли|приводит ли|эффект от\b)", q):
        return stop(
            "escalate",
            ["AGT-01", "MET-06", "MET-13"],
            "это причинный вывод по группам, в которые игроки попали сами: без A/B-теста он остаётся гипотезой",
            "Могу дать описательное сравнение групп с пометкой «гипотеза»; аналитик поставит A/B-тест.",
        )
    if re.search(r"предсказ|прогнозир|построй модель|кластериз|признак\w*.{0,40}(предсказ|определ|можно)", q):
        return stop(
            "escalate",
            ["AGT-02", "MET-10", "MET-11", "MET-12"],
            "это исследовательская задача без одобренного шаблона",
            "Передаю аналитику с собранным контекстом.",
        )
    n, _ = day_n(q)
    if re.search(r"\bltv|\broas|окупаемост", q) and n:
        if history_days and n > history_days:
            return stop(
                "escalate",
                ["AGT-05", "MET-02"],
                f"в данных {history_days} дней истории, показатель {n}-го дня не наблюдается — это прогноз, а не запрос",
                "Могу показать LTV 7-го дня; прогноз на длинный горизонт строит аналитик.",
            )
        if n != 7:
            return stop(
                "escalate",
                ["AGT-02", "MET-02"],
                f"для показателя {n}-го дня нет одобренного определения",
                "Могу показать значение 7-го дня.",
            )
    return None


# ------------------------------------------------------------------ rule parser (A3 without a model)
@implements("A3")
def parse_rules(question: str, pack: Pack, experiments: list[str]) -> Parsed:
    q = question.lower().replace("ё", "е")
    p = Parsed(source="rules")
    life, rest = lifetime_days(q)
    n, rest = day_n(rest)
    p.period_days = period_days(rest)
    p.platform = platform_of(q)

    def tpl(tid: str, **params: Any) -> Parsed:
        p.route, p.template = "template", tid
        p.params.update({k: v for k, v in params.items() if v is not None})
        return p

    if re.search(r"\bпочему\b|из-за чего|что случилось", q):
        metric = next((m for m, pat in METRIC_WORDS if re.search(pat, q)), "revenue")
        p.route, p.metrics, p.topic = "decomposition", [metric], "why"
        p.rules = ["MET-17"]
        return p
    if re.search(r"\bтест\w*|эксперимент|\ba/?b\b|аб[- ]тест|сплит", q):
        p.experiment_mention = True
        key = experiment_of(q, pack, experiments)
        if re.search(r"плат|arpu|монетиз|выручк|цен", q) or (key and "price" in key):
            return tpl("ab_monetisation", experiment_key=key, lifetime=life)
        return tpl("ab_retention", experiment_key=key, retention_day=n)
    if re.search(r"retention|ретеншн|удержани|удерживаю|возвращаем|\b[rd]\d+\b", q):
        return tpl("retention_day_n", retention_day=n, cohort_days=p.period_days)
    if re.search(r"конверси", q):
        p.conversion_target = conversion_target_of(q.replace("конверси", ""))
        if p.conversion_target == "tutorial":
            return tpl("tutorial_funnel", cohort_days=p.period_days)
        if p.conversion_target == "levels":
            return tpl("levels_funnel", cohort_days=p.period_days, lifetime=life)
        if p.conversion_target == "payment":
            return tpl("iap_arpu", cohort_days=p.period_days, lifetime=life)
        p.route, p.topic = "template", "conversion"
        p.missing = ["conversion_target"]
        return p
    if re.search(r"разметк|трекинг|теря\w* событ|сверк\w* событ|расхожден", q):
        return tpl("tracking_health", days=p.period_days)
    if re.search(r"уровн|отвал", q):
        return tpl("levels_funnel", lifetime=life)
    if re.search(r"туториал|обучени|ftue|онбординг", q):
        return tpl("tutorial_funnel", cohort_days=p.period_days)
    if re.search(r"\broas|\bcpi\b|окупа|закупк|источник\w* трафик", q):
        return tpl("ua_roas", cohort_days=p.period_days)
    if (
        re.search(r"реклам", q)
        and re.search(r"выручк|доход|arpu|приносит|ltv", q)
        and not re.search(r"по (стран|платформ|источник)", q)
    ):
        return tpl("ad_arpu", lifetime=life, cohort_days=_cohort(p.period_days))
    if re.search(r"\barpu|\bltv|приносит игрок", q):
        return tpl("iap_arpu", lifetime=life, cohort_days=_cohort(p.period_days))
    dims = [d for d, pat in DIMENSION_WORDS.items() if re.search(rf"(по|разрез\w*|топ[- ]?\d*)\s+\w*\s*({pat})", q)]
    top = re.search(r"топ[- ]?(\d+)", q)
    met = next((m for m, pat in METRIC_WORDS if re.search(pat, q)), None)
    if met and (dims or top) and met != "dau":
        p.route, p.metrics, p.dimensions = "semantic", [met], dims
        p.top_n = int(top.group(1)) if top else None
        if p.platform and p.platform != "all":
            p.filters = {"platform": [p.platform]}
        return p
    if (
        re.search(r"уникальн\w* (плат|игрок\w* .*заплат)|заплатил|платящ", q)
        or re.search(r"выручк|доход|revenue", q)
        or re.search(r"покуп", q)
    ):
        if re.search(r"событ|iap_purchase", q):
            p.pre_checks = ["tracking_health"]
            p.rules = ["Q-01"]
        return tpl("payments_summary", days=p.period_days, platform=p.platform or "all")
    if re.search(r"сесси|заход|раз в день", q):
        return tpl("sessions_per_user", days=p.period_days)
    if re.search(r"\bdau\b|активн|аудитор", q):
        return tpl("dau", days=p.period_days)
    if met:
        p.route, p.metrics = "semantic", [met]
        return p
    p.route = "free"
    return p


def _cohort(period: int | None) -> int | None:
    return period if period and period >= 7 else None


# ------------------------------------------------------------------ the model as parser
def llm_messages(
    question: str, pack: Pack, experiments: list[str], history: list[dict[str, Any]]
) -> list[dict[str, str]]:
    tpl_lines = "\n".join(
        f"- {t.id}: {t.summary}; параметры: {', '.join(t.params) or 'нет'}" for t in pack.templates.values()
    )
    met_lines = "\n".join(f"- {m.key}: {m.name}" for m in pack.metrics.values() if not m.key.startswith("portfolio"))
    system = (
        "Ты разбираешь вопрос продуктовой команды мобильной игры к аналитике. Ответь ОДНИМ JSON-объектом без "
        "пояснений. Поля:\n"
        '{"route": "template|semantic|free", "template": "id или null", "params": {}, "metrics": [], '
        '"dimensions": [], "top_n": null, "period_days": null, "platform": "ios|android|all|null", '
        '"experiment_key": null, "missing": []}\n'
        "Правила: выбирай только из каталогов ниже. template — если вопрос закрывается одобренным шаблоном. "
        "semantic — метрика из семантического слоя с разрезами. free — только если ничего не подходит. "
        "Не придумывай параметры: если автор не назвал период, день удержания, срок жизни или эксперимент, "
        "оставь параметр пустым и добавь его имя в missing. experiment_key — только из списка экспериментов, "
        "похожие не подбирай.\n"
        f"Шаблоны:\n{tpl_lines}\nМетрики:\n{met_lines}\n"
        f"Разрезы: {', '.join(pack.dimensions)}\nЭксперименты: {', '.join(experiments) or 'нет'}"
    )
    msgs = [{"role": "system", "content": system}]
    for h in history[-4:]:
        msgs.append({"role": "user", "content": h["question"]})
        msgs.append({"role": "assistant", "content": json.dumps(h["parsed"], ensure_ascii=False)})
    msgs.append({"role": "user", "content": question})
    return msgs


def from_llm(data: dict[str, Any], pack: Pack, experiments: list[str]) -> Parsed | None:
    """Validates the model's JSON against the catalog; returns None when it is unusable."""
    route = data.get("route")
    p = Parsed(source="llm")
    p.period_days = _int(data.get("period_days"))
    plat = data.get("platform")
    p.platform = plat if plat in ("ios", "android", "all") else None
    if route == "template":
        tid = data.get("template")
        if tid not in pack.templates:
            return None
        t = pack.templates[tid]
        params = data.get("params") or {}
        for k in t.params:
            v = params.get(k)
            if k == "experiment_key":
                v = data.get("experiment_key") or v
                if v not in experiments:
                    v = None
            elif k == "platform":
                v = v if v in ("ios", "android", "all") else (p.platform or "all")
            else:
                v = _int(v)
            if v is not None:
                p.params[k] = v
        p.route, p.template = "template", tid
        p.experiment_mention = tid.startswith("ab_")
    elif route == "semantic":
        mets = [m for m in data.get("metrics") or [] if m in pack.metrics]
        if not mets:
            return None
        p.route, p.metrics = "semantic", mets
        p.dimensions = [d for d in data.get("dimensions") or [] if d in pack.dimensions]
        p.top_n = _int(data.get("top_n"))
        if p.platform and p.platform != "all":
            p.filters = {"platform": [p.platform]}
    elif route == "free":
        p.route = "free"
    else:
        return None
    return p


def _int(v: Any) -> int | None:
    try:
        i = int(v)
    except (TypeError, ValueError):
        return None
    return i if 0 < i <= 3650 else None


def merge(primary: Parsed, backup: Parsed) -> Parsed:
    """Fills what the model left empty from the rule parser, when both chose the same calculation."""
    if primary.template and primary.template == backup.template:
        for k, v in backup.params.items():
            primary.params.setdefault(k, v)
    primary.period_days = primary.period_days or backup.period_days
    primary.platform = primary.platform or backup.platform
    primary.pre_checks = sorted(set(primary.pre_checks) | set(backup.pre_checks))
    primary.rules = sorted(set(primary.rules) | set(backup.rules))
    primary.experiment_mention = primary.experiment_mention or backup.experiment_mention
    return primary


# ------------------------------------------------------------------ completeness and clarification
PERIOD_OPTIONS = ["7 дней", "14 дней", "30 дней"]


@implements("A6")
def missing_slots(p: Parsed, pack: Pack) -> list[str]:
    if p.missing and p.topic == "conversion" and not p.conversion_target:
        return ["conversion_target"] + ([] if p.period_days else ["period"])
    out: list[str] = []
    if p.route == "template" and p.template:
        t = pack.templates[p.template]
        for k in ("cohort_days", "days"):
            if k in t.params and p.params.get(k) is None and p.period_days:
                p.params[k] = p.period_days
        for k in t.required:
            if p.params.get(k) is None:
                if k in ("cohort_days", "days") and p.period_days:
                    p.params[k] = p.period_days
                else:
                    out.append(k)
        for k, v in t.defaults.items():
            if k not in t.required:
                p.params.setdefault(k, v)
    elif p.route == "semantic":
        if not p.period_days:
            out.append("period")
    elif p.route == "decomposition":
        if not p.period_days:
            out.append("period")
        if not p.platform:
            out.append("platform")
    return out


@implements("A7")
def clarification(slots: list[str], experiments: list[str]) -> list[Slot]:
    ask = {
        "retention_day": Slot("retention_day", "Retention какого дня нужен?", ["D1", "D7", "D30"]),
        "cohort_days": Slot("cohort_days", "За какой период когорт установок?", PERIOD_OPTIONS),
        "days": Slot("days", "За какой период?", PERIOD_OPTIONS),
        "period": Slot("period", "За какой период сравнить?", PERIOD_OPTIONS),
        "lifetime": Slot("lifetime", "За сколько первых дней жизни игрока?", ["7 дней", "14 дней", "30 дней"]),
        "experiment_key": Slot(
            "experiment_key",
            "Эксперимента с таким названием не нашлось. Какой эксперимент имеется в виду?"
            + (f" Сейчас есть: {', '.join(experiments)}." if experiments else " Экспериментов в проекте нет."),
            experiments,
        ),
        "conversion_target": Slot("conversion_target", "Конверсия во что?", list(CONVERSION_TARGETS)),
        "platform": Slot("platform", "По какой платформе смотреть?", ["все платформы", "iOS", "Android"]),
    }
    return [ask[s] for s in slots if s in ask]


@implements("A8")
def apply_reply(p: Parsed, reply: str, slots: list[str], pack: Pack, experiments: list[str]) -> Parsed:
    """Fills the asked slots from the author's reply ('D7, за месяц', '14 дней', 'tutorial_v2')."""
    r = reply.lower().replace("ё", "е")
    life, rest = lifetime_days(r)
    n, rest = day_n(rest)
    per = period_days(rest)
    for s in slots:
        if s == "retention_day" and n:
            p.params["retention_day"] = n
        elif s in ("cohort_days", "days") and (per or (life if not n else None)):
            p.params[s] = per or life
            p.period_days = p.params[s]
        elif s == "period" and per:
            p.period_days = per
        elif s == "lifetime" and (life or per):
            p.params["lifetime"] = life or per
        elif s == "experiment_key":
            key = experiment_of(r, pack, experiments)
            if key:
                p.params["experiment_key"] = key
        elif s == "platform" and platform_of(r):
            p.platform = platform_of(r)
        elif s == "conversion_target":
            target = conversion_target_of(r)
            if target:
                p.conversion_target = target
                p.missing = []
                p.template = {"payment": "iap_arpu", "tutorial": "tutorial_funnel", "levels": "levels_funnel"}[target]
                if per:
                    p.period_days = per
                if target == "payment":
                    p.params.setdefault("lifetime", life or 7)
    return p


@implements("E5")
def follow_up(previous: Parsed, question: str, pack: Pack, experiments: list[str]) -> Parsed | None:
    """'а по iOS?', 'а за месяц?', 'а D30?' — a modifier of the previous calculation, not a new question."""
    q = question.lower().strip()
    if not re.match(r"^(а|и|теперь|тогда|а если)\b", q) or len(q.split()) > 8:
        return None
    p = Parsed.from_dict(json.loads(json.dumps(previous.as_dict())))
    p.source, p.missing = "follow-up", []
    life, rest = lifetime_days(q)
    n, rest = day_n(rest)
    per = period_days(rest)
    plat = platform_of(q)
    changed = False
    if p.template:
        t = pack.templates[p.template]
        if n and "retention_day" in t.params:
            p.params["retention_day"], changed = n, True
        if per:
            for k in ("cohort_days", "days"):
                if k in t.params:
                    p.params[k], changed = per, True
        if life and "lifetime" in t.params:
            p.params["lifetime"], changed = life, True
        if plat and "platform" in t.params:
            p.params["platform"], changed = plat, True
    if per:
        p.period_days, changed = per, True
    if plat:
        p.platform, changed = plat, True
        if p.route in ("semantic", "decomposition"):
            p.filters = {"platform": [plat]} if plat != "all" else {}
    dims = [d for d, pat in DIMENSION_WORDS.items() if re.search(rf"по\s+\w*\s*({pat})", q)]
    if dims and p.route == "semantic":
        p.dimensions, changed = dims, True
    return p if changed else None
