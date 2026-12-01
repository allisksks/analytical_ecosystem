"""Agent engine: the TO-BE process of homework 1 as deterministic orchestration over skills.

The model is used where the skill graph marks a skill as cognitive and a model actually helps (A3 parameter
extraction, B4 SQL generation, B7 repair, D1 wording). Everything that decides — guards, completeness, route,
checks, confidence, outcome — is code with named rules, so every decision is reproducible and explainable
(«Почему так» in every reply).

Execution levels, from the most to the least trusted:
1. approved template (B1 → B3): methodology fixed by an analyst;
2. semantic layer (A4): metric definitions are closed, SQL is compiled, not written;
3. generated SQL (B4): three candidates, accepted only when their results agree (self-consistency).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, cast

from app.core.errors import FeatureDisabled, UpstreamError
from app.modules.agent import understanding as und
from app.modules.agent.knowledge import RULE_NOTES, Pack, load_pack
from app.modules.agent.ports import DataPort, KnowledgePort, QueryFailed, QueryRejected, QueryResult, SemanticQuery
from app.modules.agent.skills import SKILLS, implements
from app.modules.ai import exam, prompts
from app.modules.ai.gateway import AiGateway

LEVEL_CONFIDENCE = {"template": 0.95, "semantic": 0.93, "decomposition": 0.85, "generated": 0.78, "ready": 0.9}
LEVEL_NAMES = {
    "template": "одобренный шаблон",
    "semantic": "семантический слой",
    "decomposition": "разложение по семантическому слою",
    "generated": "сгенерированный SQL, проверенный самосогласованием",
    "ready": "готовый ответ из базы знаний",
}
MAX_REPAIRS = 2
CANDIDATES = 3
SRM_P = 0.001
TRACKING_MIN_SHARE = 0.8
MAX_ROWS_IN_REPLY = 200


# ------------------------------------------------------------------ reply and trace
@dataclass
class Step:
    skill: str
    name: str
    status: str  # ok | warn | fail | skip
    detail: str = ""
    ms: float = 0


@dataclass
class AgentReply:
    outcome: str  # answer | clarify | escalate | refuse
    text: str
    reason: str
    rules: list[dict[str, str]] = field(default_factory=list)
    confidence: float | None = None
    level: str | None = None
    echo: str = ""
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    chart: dict[str, Any] | None = None
    clarify: list[dict[str, Any]] = field(default_factory=list)
    escalation: dict[str, Any] | None = None
    alternative: str = ""
    notes: list[str] = field(default_factory=list)
    kb_item_id: str | None = None
    parsed: dict[str, Any] = field(default_factory=dict)
    trace: list[Step] = field(default_factory=list)
    llm_used: bool = False
    degraded: bool = False
    model: str | None = None
    elapsed_ms: float = 0

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["rows"] = [[_jsonable(v) for v in r] for r in self.rows]
        return d


def _jsonable(v: Any) -> Any:
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, int | float | str | bool) or v is None:
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


class Trace:
    def __init__(self) -> None:
        self.steps: list[Step] = []
        self._t = time.perf_counter()

    def add(self, skill: str, status: str, detail: str = "") -> None:
        now = time.perf_counter()
        self.steps.append(Step(skill, SKILLS[skill].name, status, detail, round((now - self._t) * 1000, 1)))
        self._t = now


@dataclass
class Context:
    question: str
    role: str = ""
    channel: str = "web"
    pending: dict[str, Any] | None = None  # {"parsed": {...}, "slots": [...], "question": "..."} awaiting a reply
    previous: dict[str, Any] | None = None  # parsed request of the last answer in this conversation
    history: list[dict[str, Any]] = field(default_factory=list)
    use_cache: bool = True


# ------------------------------------------------------------------ formatting
PCT_COLS = re.compile(r"retention|share|conversion|_rate|roas|доля", re.I)
MONEY_COLS = re.compile(r"revenue|arpu|ltv|cpi|spend|usd|check|arppu|arpdau", re.I)


def fmt(col: str, v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, datetime | date):
        return v.isoformat()[:10]
    if isinstance(v, bool) or not isinstance(v, int | float):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return str(v)
    f = float(v)
    if PCT_COLS.search(col) and abs(f) <= 5:
        return f"{f * 100:.1f}%"
    if MONEY_COLS.search(col):
        return f"${f:,.2f}".replace(",", " ")
    if f == int(f):
        return f"{int(f):,}".replace(",", " ")
    return f"{f:,.2f}".replace(",", " ")


def _is_num(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, int | float):
        return not (isinstance(v, float) and math.isnan(v))
    try:
        float(v)
    except (TypeError, ValueError):
        return False
    return not isinstance(v, str)


ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ][\d:.+Z-]*)?$")


def _is_date(v: Any) -> bool:
    """Dates come as objects from DuckDB and as ISO strings from the platform query service (JSON)."""
    return isinstance(v, date | datetime) or (isinstance(v, str) and bool(ISO_DATE.match(v)))


def facts(columns: list[str], rows: list[list[Any]]) -> list[str]:
    """Deterministic statements about the result: the only numbers an answer may contain."""
    if not rows:
        return ["Расчёт вернул пустой результат."]
    num_cols = [
        i
        for i, c in enumerate(columns)
        if all(_is_num(r[i]) or r[i] is None for r in rows) and any(_is_num(r[i]) for r in rows)
    ]
    label_cols = [i for i in range(len(columns)) if i not in num_cols]
    if len(rows) == 1:
        return ["; ".join(f"{columns[i]}: {fmt(columns[i], rows[0][i])}" for i in range(len(columns)))]
    if label_cols and all(_is_date(r[label_cols[0]]) for r in rows) and num_cols:
        x = label_cols[0]
        main = max(num_cols, key=lambda i: (bool(PCT_COLS.search(columns[i]) or MONEY_COLS.search(columns[i])), i))
        vals = [float(r[main]) for r in rows if _is_num(r[main])]
        c = columns[main]
        first, last = rows[0], rows[-1]
        out = [
            f"{c} за {len(rows)} точек, с {fmt('', first[x])} по {fmt('', last[x])}: "
            f"последнее значение {fmt(c, last[main])}, минимум {fmt(c, min(vals))}, максимум {fmt(c, max(vals))}, "
            f"среднее {fmt(c, sum(vals) / len(vals))}."
        ]
        return out
    out = []
    for r in rows[:10]:
        label = " / ".join(fmt(columns[i], r[i]) for i in label_cols) or "строка"
        out.append(f"{label}: " + ", ".join(f"{columns[i]} {fmt(columns[i], r[i])}" for i in num_cols))
    if len(rows) > 10:
        out.append(f"…и ещё {len(rows) - 10} строк.")
    return out


NUM_RE = re.compile(r"(?<![\w.])\d[\d\s]*(?:[.,]\d+)?%?")


ISO_IN_TEXT = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def numbers_of(text: str) -> set[str]:
    """Numbers stated in a text; ISO dates are not numbers and are ignored."""
    text = ISO_IN_TEXT.sub(" ", text)
    return {re.sub(r"\s", "", m.group(0)).replace(",", ".").rstrip("%").rstrip(".") for m in NUM_RE.finditer(text)}


def date_forms(text: str) -> set[str]:
    """Ways a model may write the dates of the facts: 01.11, 1.11, 01.11.2026, 1, 2026."""
    out: set[str] = set()
    for y, m, d in ISO_IN_TEXT.findall(text):
        for dd in {d, d.lstrip("0")}:
            out |= {f"{dd}.{m}", f"{dd}.{m}.{y}", dd}
        out |= {y, m, m.lstrip("0")}
    return out


# ------------------------------------------------------------------ the agent
class Agent:
    def __init__(
        self,
        data: DataPort,
        kb: KnowledgePort,
        llm: AiGateway | None = None,
        *,
        app_id: str = "iron_shells",
        pack: Pack | None = None,
        threshold: float = 0.7,
        today: date | None = None,
    ) -> None:
        self.data, self.kb, self.llm = data, kb, llm
        self.app_id = app_id
        self.pack = pack or load_pack()
        self.threshold = threshold
        self.today = today or date.today()
        self._llm_used, self._model, self._degraded = (
            False,
            cast(str | None, None),
            False,
        )  # same clock as CURRENT_DATE of the data source

    @property
    def llm_on(self) -> bool:
        return bool(self.llm and self.llm.enabled)

    async def _chat(self, messages: list[dict[str, str]], **kw: Any) -> str | None:
        if not self.llm_on or self.llm is None:
            return None
        try:
            res = await self.llm.chat(messages, **kw)
        except (FeatureDisabled, UpstreamError):
            self._degraded = True  # the step falls back to rules / facts; the reply is marked
            return None
        self._llm_used = True
        self._model = res.model
        return res.text

    # ------------------------------------------------------------------ entry point
    async def ask(self, ctx: Context) -> AgentReply:
        started = time.perf_counter()
        self._llm_used, self._model, self._degraded = False, None, False
        tr = Trace()
        reply = await self._ask(ctx, tr)
        reply.trace = tr.steps
        reply.llm_used, reply.model, reply.degraded = self._llm_used, self._model, self._degraded
        reply.elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        return reply

    @implements("A1")
    def accept(self, ctx: Context, tr: Trace) -> str | None:
        q = " ".join((ctx.question or "").split())
        if not q:
            tr.add("A1", "fail", "пустой вопрос")
            return None
        if len(q) > 2000:
            q = q[:2000]
        tr.add("A1", "ok", f"канал {ctx.channel}" + (f", роль {ctx.role}" if ctx.role else ""))
        return q

    async def _ask(self, ctx: Context, tr: Trace) -> AgentReply:
        q = self.accept(ctx, tr)
        if q is None:
            return AgentReply("refuse", "Вопрос пустой. Напишите, что нужно посчитать.", "пустой запрос")
        experiments = await self.data.experiments()
        history = await self.data.history_days()

        # ---- understanding
        if ctx.pending:
            p = und.Parsed.from_dict(ctx.pending["parsed"])
            slots = list(ctx.pending.get("slots", []))
            fresh = und.classify(q, self.pack, self.app_id, history)
            if fresh is not None:
                p = fresh
            else:
                p = und.apply_reply(p, q, slots, self.pack, experiments)
                tr.add("A8", "ok", f"ответ на уточнение: {q}")
        else:
            guard = und.classify(q, self.pack, self.app_id, history)
            if guard is not None:
                tr.add("A2", "ok", f"{guard.verdict}: {', '.join(guard.rules)}")
                return await self._terminal(q, guard, tr, ctx)
            tr.add("A2", "ok", "запрет и эскалация не требуются")
            p = await self._understand(q, ctx, experiments, tr)

        if p.verdict:
            return await self._terminal(q, p, tr, ctx)

        if p.route == "semantic":
            self.map_semantic(p, tr)

        # ---- completeness
        slots = und.missing_slots(p, self.pack)
        if slots:
            tr.add("A6", "warn", "не хватает: " + ", ".join(slots))
            asks = und.clarification(slots, experiments)
            if "experiment_key" in slots:
                p.rules = sorted(set(p.rules) | {"Q-03"})
            tr.add("A7", "ok", " / ".join(a.question for a in asks))
            if p.template:
                p.rules = sorted(
                    set(p.rules) | {r for r in self.pack.templates[p.template].rules if r.startswith("MET-01")}
                )
            return AgentReply(
                "clarify",
                "\n".join(a.question for a in asks),
                "в вопросе не хватает параметров, без которых расчёт будет угадыванием: " + ", ".join(slots),
                rules=self._rules(p.rules),
                clarify=[asdict(a) for a in asks],
                parsed=p.as_dict(),
            )
        tr.add("A6", "ok", "постановка полная")
        echo = self.echo(p, tr)

        # ---- ready answer
        key = self.canonical_key(p)
        if ctx.use_cache and not re.search(r"пересчита|заново|обнови", q.lower()):
            ready = await self.find_ready(key, tr)
            if ready is not None:
                prev = ready.reply or {}
                return AgentReply(
                    "answer",
                    f"Такой расчёт уже есть в базе знаний ({ready.created}). " + (prev.get("text") or ready.summary),
                    "найден готовый ответ на тот же запрос за сегодня, пересчёт не нужен; чтобы пересчитать, "
                    "напишите «пересчитай»",
                    rules=prev.get("rules") or [],
                    confidence=LEVEL_CONFIDENCE["ready"],
                    level="ready",
                    echo=echo,
                    sql=prev.get("sql"),
                    columns=prev.get("columns") or [],
                    rows=prev.get("rows") or [],
                    chart=prev.get("chart"),
                    notes=prev.get("notes") or [],
                    kb_item_id=ready.id,
                    parsed=p.as_dict(),
                )
        else:
            tr.add("A5", "skip", "запрошен пересчёт")

        # ---- calculation
        return await self._calculate(q, p, echo, key, tr, ctx)

    async def _understand(self, q: str, ctx: Context, experiments: list[str], tr: Trace) -> und.Parsed:
        if ctx.previous:
            prev = und.Parsed.from_dict(ctx.previous)
            fu = und.follow_up(prev, q, self.pack, experiments)
            if fu is not None:
                tr.add("E5", "ok", "уточнение предыдущего расчёта")
                return fu
        rules = und.parse_rules(q, self.pack, experiments)
        p = rules
        if rules.route in ("template", "decomposition"):
            # an approved calculation is recognised: the model is not asked, so it cannot invent a missing
            # parameter (the author is asked instead), and the answer is faster and cheaper
            tr.add("A3", "ok", f"правила: {p.template or p.route} {p.params or ''}".strip())
            return p
        if self.llm_on:
            text = await self._chat(und.llm_messages(q, self.pack, experiments, ctx.history), temperature=0)
            llm = None
            if text:
                try:
                    llm = und.from_llm(prompts.parse_json_object(text), self.pack, experiments)
                except (ValueError, json.JSONDecodeError):
                    llm = None
            if llm is None:
                self._degraded = True
                tr.add("A3", "warn", "модель недоступна или ответила вне схемы — разбор правилами")
            elif llm.route == "free" and rules.route not in (None, "free"):
                tr.add("A3", "warn", f"модель не нашла шаблон, правила нашли {rules.template or rules.route}")
            else:
                if (llm.template or llm.route) != (rules.template or rules.route):
                    llm.rules.append("AGT-06")
                p = und.merge(llm, rules)
                tr.add("A3", "ok", f"модель: {p.template or p.route} {p.params or ''}".strip())
        else:
            self._degraded = self.llm is not None
            tr.add("A3", "ok", f"правила: {p.template or p.route} {p.params or ''}".strip())
        return p

    @implements("A4")
    def map_semantic(self, p: und.Parsed, tr: Trace) -> None:
        mets = [m for m in p.metrics if m in self.pack.metrics]
        dims = [d for d in p.dimensions if d in self.pack.dimensions]
        p.metrics, p.dimensions = mets, dims
        names = ", ".join(self.pack.metrics[m].name for m in mets)
        tr.add("A4", "ok" if mets else "fail", f"метрики: {names}; разрезы: {', '.join(dims) or 'нет'}")

    @implements("A9")
    def echo(self, p: und.Parsed, tr: Trace) -> str:
        if p.route == "template" and p.template:
            t = self.pack.templates[p.template]
            params = ", ".join(f"{k}={v}" for k, v in sorted(p.params.items()) if k in t.params)
            text = f"Понял так: {t.summary.lower()}" + (f" ({params})" if params else "")
        elif p.route in ("semantic", "decomposition"):
            names = ", ".join(self.pack.metrics[m].name for m in p.metrics)
            text = f"Понял так: {names}"
            if p.dimensions:
                text += " по " + ", ".join(p.dimensions)
            if p.top_n:
                text += f", топ-{p.top_n}"
            if p.period_days:
                text += f", за {p.period_days} дн."
            if p.platform and p.platform != "all":
                text += f", платформа {p.platform}"
            if p.route == "decomposition":
                text += ", сравнение с предыдущим периодом той же длины"
        else:
            text = "Понял так: шаблона и метрики под вопрос нет, строю SQL по схеме данных"
        tr.add("A9", "ok", text)
        return text + ". Если не так — поправьте, пересчитаю."

    def canonical_key(self, p: und.Parsed) -> str:
        body = {
            "route": p.route,
            "template": p.template,
            "params": p.params,
            "metrics": p.metrics,
            "dims": p.dimensions,
            "top": p.top_n,
            "period": p.period_days,
            "platform": p.platform,
            "filters": p.filters,
            "app": self.app_id,
            "day": self.today.isoformat(),
        }
        return "agent:" + hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:24]

    @implements("A5")
    async def find_ready(self, key: str, tr: Trace) -> Any:
        found = await self.kb.find(key)
        tr.add("A5", "ok", f"найден ответ {found.id}" if found else "готового ответа нет")
        return found

    # ------------------------------------------------------------------ calculation
    async def _calculate(self, q: str, p: und.Parsed, echo: str, key: str, tr: Trace, ctx: Context) -> AgentReply:
        warnings: list[str] = []
        notes: list[str] = []
        rules = list(p.rules)
        pre_checks = set(p.pre_checks)
        if p.template and p.template.startswith("ab_"):
            pre_checks.add("ab_srm")
        if p.template == "payments_summary" and p.params.get("platform") == "ios":
            pre_checks.add("tracking_health")

        # pre-checks C4 / C5 run before the main calculation: a broken experiment stops the answer
        if "ab_srm" in pre_checks:
            srm = await self.check_srm(str(p.params.get("experiment_key")), tr)
            if srm is not None:
                return self._escalate(q, p, srm, ["MET-15"], tr, ctx, echo=echo)
        else:
            tr.add("C4", "skip", "вопрос не про эксперимент")
        if "tracking_health" in pre_checks:
            note = await self.check_tracking(p, tr)
            if note:
                notes.append(note)
                rules += ["Q-01", "MET-09"]
        else:
            tr.add("C5", "skip", "сверка источников не требуется")

        level = p.route or "free"
        result: QueryResult | None = None
        try:
            if p.route == "template" and p.template:
                t = self.choose_template(p, tr)
                rules += list(t.rules)
                notes += self.data_quirks(p, rules, tr)
                sql = self.render_template(p, tr)
                await self.guard_check(sql, tr)
                tr.add("B6", "skip", "одобренный шаблон, пробный запуск не нужен")
                result = await self.full_run(sql, tr)
                level = "template"
            elif p.route == "semantic":
                tr.add("B1", "skip", "метрика из семантического слоя, шаблон не нужен")
                rules.append("SQL-06")
                notes += self.data_quirks(p, rules, tr)
                result = await self.semantic_run(p, tr)
                level = "semantic"
            elif p.route == "decomposition":
                tr.add("B1", "skip", "разложение по семантическому слою")
                result = await self.decomposition_run(p, tr)
                rules.append("MET-17")
                level = "decomposition"
            else:
                tr.add("B1", "warn", "подходящего шаблона нет")
                gen = await self.generate(q, tr)
                if isinstance(gen, str):
                    return self._escalate(q, p, gen, ["AGT-04" if "разош" in gen else "AGT-02"], tr, ctx, echo=echo)
                result = gen
                level = "generated"
        except QueryRejected as exc:
            tr.add("B5", "fail", str(exc))
            return self._refuse(q, p, f"защита запросов отклонила расчёт: {exc}", ["SEC-01"], "", tr)
        except QueryFailed as exc:
            tr.add("C1", "fail", str(exc))
            return self._escalate(q, p, f"расчёт упал на источнике: {exc}", [], tr, ctx, echo=echo)

        if p.top_n and p.metrics and result.rows:
            mi = result.columns.index(p.metrics[0])
            result.rows = sorted(result.rows, key=lambda r: -(float(r[mi]) if _is_num(r[mi]) else -math.inf))[: p.top_n]

        warnings += self.check_scale(result, tr, notes)
        method_warn, method_rules = self.check_method(result, level, tr)
        warnings += method_warn
        rules += method_rules
        conf = self.confidence(level, warnings, p, tr)
        outcome = self.decide(conf, tr)
        if outcome == "escalate":
            return self._escalate(
                q,
                p,
                f"уверенность {conf:.2f} ниже порога {self.threshold:.2f}: " + "; ".join(warnings),
                ["AGT-03"],
                tr,
                ctx,
                echo=echo,
                result=result,
            )

        rules = list(dict.fromkeys(rules))
        notes += [RULE_NOTES[r] for r in rules if r in RULE_NOTES and RULE_NOTES[r] not in notes]
        text = await self.compose(q, result, notes, tr)
        chart = self.chart(result, tr)
        reason = (
            f"уровень расчёта — {LEVEL_NAMES[level]}; уверенность {conf:.2f} (порог {self.threshold:.2f})"
            + (f"; учтены правила {', '.join(rules)}" if rules else "")
            + (f"; замечания: {'; '.join(warnings)}" if warnings else "")
        )
        reply = AgentReply(
            "answer",
            text,
            reason,
            rules=self._rules(rules),
            confidence=round(conf, 2),
            level=level,
            echo=echo,
            sql=result.sql,
            columns=result.columns,
            rows=result.rows[:MAX_ROWS_IN_REPLY],
            chart=chart,
            notes=notes,
            parsed=p.as_dict(),
        )
        reply.kb_item_id = await self.save_kb(key, q, reply, tr)
        publish(reply, ctx.channel)
        tr.add("D3", "ok", f"ответ отправлен в канал {ctx.channel}")
        return reply

    @implements("B1")
    def choose_template(self, p: und.Parsed, tr: Trace) -> Any:
        t = self.pack.templates[str(p.template)]
        tr.add("B1", "ok", f"{t.id}: {t.summary}")
        return t

    @implements("B2")
    def data_quirks(self, p: und.Parsed, rules: list[str], tr: Trace) -> list[str]:
        notes: list[str] = []
        if p.route == "semantic" and "payers" in p.metrics:
            notes.append(
                "Платящие из витрины — сумма дневных платящих; уникальных за период считаю по payments (Q-08)."
            )
            rules.append("Q-08")
        if p.route == "semantic" and any(m in ("revenue", "iap_revenue") for m in p.metrics):
            rules.append("MET-09")
        quirks = [r for r in rules if r.startswith("Q-")]
        tr.add(
            "B2",
            "ok",
            ("учтены особенности " + ", ".join(dict.fromkeys(quirks)))
            if quirks
            else "особенностей данных для запроса нет",
        )
        return notes

    @implements("B3")
    def render_template(self, p: und.Parsed, tr: Trace) -> str:
        t = self.pack.templates[str(p.template)]
        sql = t.render(p.params)
        tr.add(
            "B3", "ok", ", ".join(f"{k}={v}" for k, v in sorted({**t.defaults, **p.params}.items()) if k in t.params)
        )
        return sql

    @implements("B5")
    async def guard_check(self, sql: str, tr: Trace) -> str:
        checked = await self.data.validate(sql)
        tr.add("B5", "ok", "только чтение, доступ к таблицам разрешён")
        return checked

    @implements("B6")
    async def probe(self, sql: str, tr: Trace) -> QueryResult:
        res = await self.data.run(sql, limit=50, probe=True)
        tr.add("B6", "ok", f"пробный запуск: {len(res.rows)} строк")
        return res

    @implements("C1")
    async def full_run(self, sql: str, tr: Trace) -> QueryResult:
        res = await self.data.run(sql)
        tr.add("C1", "ok", f"{len(res.rows)} строк за {res.elapsed_ms:.0f} мс")
        return res

    async def semantic_run(self, p: und.Parsed, tr: Trace) -> QueryResult:
        sq = SemanticQuery(
            metrics=p.metrics,
            dimensions=p.dimensions,
            date_from=self.today - timedelta(days=p.period_days or 30),
            filters=p.filters,
            grain="day" if not p.dimensions and not p.top_n else "none",
        )
        res = await self.data.semantic(sq)
        tr.add("C1", "ok", f"семантический слой: {len(res.rows)} строк")
        return res

    async def decomposition_run(self, p: und.Parsed, tr: Trace) -> QueryResult:
        n = p.period_days or 7
        cur_from, prev_from = self.today - timedelta(days=n), self.today - timedelta(days=2 * n)
        metric = p.metrics[0]
        rows: list[list[Any]] = []
        sqls: list[str] = []
        for dim in ("platform", "source", "country"):
            cur = await self.data.semantic(SemanticQuery([metric], [dim], date_from=cur_from, filters=p.filters))
            prev = await self.data.semantic(
                SemanticQuery(
                    [metric], [dim], date_from=prev_from, date_to=cur_from - timedelta(days=1), filters=p.filters
                )
            )
            sqls += [cur.sql, prev.sql]
            before = {r[0]: r[1] for r in prev.rows}
            for r in cur.rows:
                b, a = before.get(r[0]), r[1]
                delta = (float(a or 0) - float(b or 0)) if b is not None else None
                rows.append([dim, r[0], b, a, delta, (delta / float(b)) if b and delta is not None else None])
        rows.sort(key=lambda r: (r[0], r[4] if r[4] is not None else 0))
        tr.add("C1", "ok", f"разложение по 3 разрезам: {len(rows)} строк")
        return QueryResult(
            ["разрез", "значение", f"{metric}_before", f"{metric}_after", "delta", "delta_share"],
            rows,
            ";\n".join(sqls),
        )

    # ------------------------------------------------------------------ generation (level 3)
    @implements("B4")
    async def generate(self, q: str, tr: Trace) -> QueryResult | str:
        if not self.llm_on:
            tr.add("B4", "fail", "модель недоступна")
            return "подходящего шаблона нет, а генерация SQL без модели недоступна"
        tables = await self.data.schema()
        names = {t.name for t in tables}
        examples = prompts.select_examples(q, self.pack.golden, names)
        metrics = [f"{m.key}: {m.name}" for m in self.pack.metrics.values()]
        base = prompts.sql_messages(q, "postgres", tables, examples, metrics)
        results: list[QueryResult] = []
        for i in range(CANDIDATES):
            text = await self._chat(base, temperature=0.0 if i == 0 else 0.6)
            if text is None:
                break
            sql, _ = prompts.extract_sql(text)
            res = await self.repair(base, text, sql, tr)
            if res is not None:
                results.append(res)
        tr.add("B4", "ok" if results else "fail", f"рабочих вариантов SQL: {len(results)} из {CANDIDATES}")
        if not results:
            return "ни один вариант SQL не прошёл проверку и пробный запуск"
        # self-consistency: the answer is the result most candidates agree on
        groups: list[list[QueryResult]] = []
        for r in results:
            rows = [tuple(x) for x in r.rows]
            for g in groups:
                if exam.same_result([tuple(x) for x in g[0].rows], rows, ordered=False):
                    g.append(r)
                    break
            else:
                groups.append([r])
        best = max(groups, key=len)
        if len(best) < 2:
            tr.add("C1", "warn", f"варианты разошлись: {len(groups)} разных результатов")
            return f"варианты SQL разошлись между собой ({len(groups)} разных результатов) — нужен аналитик"
        tr.add("C1", "ok", f"{len(best)} из {len(results)} вариантов дали одинаковый результат")
        return best[0]

    @implements("B7")
    async def repair(self, base: list[dict[str, str]], answer: str, sql: str, tr: Trace) -> QueryResult | None:
        msgs = [*base, {"role": "assistant", "content": answer}]
        for attempt in range(MAX_REPAIRS + 1):
            try:
                await self.data.validate(sql)
                return await self.data.run(sql)
            except (QueryRejected, QueryFailed) as exc:
                if attempt == MAX_REPAIRS:
                    tr.add("B7", "fail", f"после {MAX_REPAIRS} исправлений: {exc}")
                    return None
                tr.add("B7", "warn", f"попытка {attempt + 1}: {str(exc)[:160]}")
                msgs.append(prompts.repair_message(sql, str(exc)))
                text = await self._chat(msgs, temperature=0)
                if text is None:
                    return None
                msgs.append({"role": "assistant", "content": text})
                sql, _ = prompts.extract_sql(text)
        return None

    # ------------------------------------------------------------------ checks
    @implements("C2")
    def check_scale(self, res: QueryResult, tr: Trace, notes: list[str] | None = None) -> list[str]:
        warn: list[str] = []
        trimmed = self._trim_incomplete(res)
        if trimmed and notes is not None:
            notes.append(
                f"Исключены последние точки ({trimmed}) с нулевым значением доли: данные за эти дни ещё не загружены."
            )
        if not res.rows:
            warn.append("пустой результат")
        if res.truncated:
            warn.append("результат обрезан лимитом строк")
        for i, c in enumerate(res.columns):
            vals = [float(r[i]) for r in res.rows if _is_num(r[i])]
            if not vals:
                continue
            if (
                PCT_COLS.search(c)
                and not c.startswith("delta")
                and "roas" not in c.lower()
                and any(v < 0 or v > 1.0001 for v in vals)
            ):
                warn.append(f"доля {c} вне диапазона 0–1")
            if re.search(r"users|installs|payers|purchases|dau|count", c) and any(v < 0 for v in vals):
                warn.append(f"отрицательные значения в {c}")
        tr.add(
            "C2", "warn" if warn else "ok", "; ".join(warn) or f"{len(res.rows)} строк, значения в допустимых пределах"
        )
        return warn

    @staticmethod
    def _trim_incomplete(res: QueryResult) -> int:
        """Trailing cohorts with a zero share in a time series: the data for the last days is not loaded yet."""
        if len(res.rows) < 4 or not all(_is_date(r[0]) for r in res.rows):
            return 0
        pct = [i for i, c in enumerate(res.columns) if PCT_COLS.search(c)]
        if not pct:
            return 0
        i = pct[-1]
        k = 0
        while k < len(res.rows) - 2 and _is_num(res.rows[-1 - k][i]) and float(res.rows[-1 - k][i]) == 0:
            k += 1
        if k and any(_is_num(r[i]) and float(r[i]) > 0 for r in res.rows[: len(res.rows) - k]):
            res.rows = res.rows[: len(res.rows) - k]
            return k
        return 0

    @implements("C3")
    def check_method(self, res: QueryResult, level: str, tr: Trace) -> tuple[list[str], list[str]]:
        if level != "generated":
            tr.add("C3", "ok", "методология зафиксирована шаблоном или семантическим слоем")
            return [], []
        sql = res.sql.lower()
        warn, rules = [], []
        if re.search(r"\bevents\b", sql) and "event_date" not in sql:
            warn.append("чтение events без фильтра по дате")
            rules.append("SQL-01")
        if re.search(r"\bevents\b", sql) and "event_name" not in sql:
            warn.append("чтение events без фильтра по событию")
            rules.append("SQL-02")
        if len(res.rows) > 1 and "order by" not in sql:
            warn.append("итоговый запрос не отсортирован")
            rules.append("SQL-06")
        if re.search(r"/\s*(count|sum)\(", sql) and "nullif" not in sql:
            warn.append("деление без защиты от нуля")
            rules.append("SQL-07")
        tr.add("C3", "warn" if warn else "ok", "; ".join(warn) or "типовые ошибки SQL не найдены")
        return warn, rules

    @implements("C4")
    async def check_srm(self, experiment_key: str, tr: Trace) -> str | None:
        from scipy.stats import chisquare

        sql = self.pack.templates["ab_srm"].render({"experiment_key": experiment_key})
        res = await self.data.run(sql)
        users = [int(r[1]) for r in res.rows]
        if len(users) < 2:
            tr.add("C4", "fail", "в эксперименте меньше двух групп")
            return "в эксперименте меньше двух групп — сравнивать нечего"
        pval = float(chisquare(users).pvalue)
        shares = ", ".join(f"{r[0]} {float(r[2]) * 100:.1f}%" for r in res.rows)
        if pval < SRM_P:
            tr.add("C4", "fail", f"SRM: {shares}, p={pval:.2g}")
            return f"доли групп {shares} отличаются от плановых (p={pval:.2g}): при нарушении SRM вывод не формируется"
        tr.add("C4", "ok", f"SRM нет: {shares}, p={pval:.2f}")
        return None

    @implements("C5")
    async def check_tracking(self, p: und.Parsed, tr: Trace) -> str | None:
        days = p.params.get("days") or p.period_days or 30
        res = await self.data.run(self.pack.templates["tracking_health"].render({"days": days}))
        plat = p.params.get("platform") or p.platform
        bad = [
            r
            for r in res.rows
            if (not plat or plat == "all" or r[0] == plat) and _is_num(r[4]) and float(r[4]) < TRACKING_MIN_SHARE
        ]
        if not bad:
            tr.add("C5", "ok", "событие покупки сходится с отчётом стора")
            return None
        worst = min(bad, key=lambda r: float(r[4]))
        detail = f"{worst[0]} {worst[1]}: до аналитики доходит {float(worst[4]) * 100:.0f}% покупок"
        tr.add("C5", "warn", detail)
        return (
            f"Событие покупки теряется ({detail}), поэтому считаю по отчёту стора (payments), а не по событию. "
            "Это инцидент разметки — передайте его команде клиента."
        )

    @implements("C6")
    def confidence(self, level: str, warnings: list[str], p: und.Parsed, tr: Trace) -> float:
        conf = LEVEL_CONFIDENCE.get(level, 0.6)
        reasons = [f"база {conf:.2f} ({LEVEL_NAMES.get(level, level)})"]
        for w in warnings:
            penalty = 0.4 if "пуст" in w or "вне диапазона" in w else 0.1
            conf -= penalty
            reasons.append(f"−{penalty:.2f} {w}")
        if "AGT-06" in p.rules:
            conf -= 0.1
            reasons.append("−0.10 модель и правила выбрали разные расчёты")
        conf = max(0.0, min(1.0, conf))
        tr.add("C6", "ok", f"{conf:.2f}: " + "; ".join(reasons))
        return conf

    @implements("C7")
    def decide(self, conf: float, tr: Trace) -> str:
        outcome = "answer" if conf >= self.threshold else "escalate"
        tr.add("C7", "ok", f"{outcome}: уверенность {conf:.2f}, порог {self.threshold:.2f}")
        return outcome

    # ------------------------------------------------------------------ answer
    @implements("D1")
    async def compose(self, q: str, res: QueryResult, notes: list[str], tr: Trace) -> str:
        base = facts(res.columns, res.rows)
        text = " ".join(base)
        if self.llm_on:
            msgs = [
                {
                    "role": "system",
                    "content": (
                        "Ты аналитик мобильной игры. Перескажи результат расчёта для продуктовой команды в 2–4 "
                        "предложениях по-русски. Используй ТОЛЬКО числа из фактов, не округляй их иначе, не добавляй "
                        "причин и выводов, которых нет в фактах."
                    ),
                },
                {"role": "user", "content": f"Вопрос: {q}\nФакты:\n" + "\n".join(base)},
            ]
            llm_text = await self._chat(msgs, temperature=0.2)
            if llm_text:
                allowed = numbers_of(" ".join(base) + " " + q) | date_forms(" ".join(base))
                extra = numbers_of(llm_text) - allowed
                if extra:
                    tr.add("D1", "warn", f"модель добавила числа {sorted(extra)[:5]} — ответ собран из фактов")
                else:
                    text = llm_text.strip()
                    tr.add("D1", "ok", "текст модели, все числа сверены с результатом")
                    return text + ("\n\n" + "\n".join(f"• {n}" for n in notes) if notes else "")
        tr.add("D1", "ok", "текст собран из фактов расчёта")
        return text + ("\n\n" + "\n".join(f"• {n}" for n in notes) if notes else "")

    @implements("D2")
    def chart(self, res: QueryResult, tr: Trace) -> dict[str, Any] | None:
        if len(res.rows) < 2:
            tr.add("D2", "skip", "одно значение — график не нужен")
            return None
        num = [i for i, c in enumerate(res.columns) if all(_is_num(r[i]) or r[i] is None for r in res.rows)]
        lab = [i for i in range(len(res.columns)) if i not in num]
        if not num:
            tr.add("D2", "skip", "нет числовых колонок")
            return None
        x = lab[0] if lab else 0
        is_time = all(_is_date(r[x]) for r in res.rows)
        ys = [res.columns[i] for i in num if i != x]
        pct = [c for c in ys if PCT_COLS.search(c)]
        y = pct[:2] or ys[-1:]
        spec = {
            "type": "line" if is_time else "bar",
            "x": res.columns[x],
            "y": y,
            "series": res.columns[lab[1]] if len(lab) > 1 else None,
        }
        tr.add("D2", "ok", f"{spec['type']}: {spec['x']} → {', '.join(y)}")
        return spec

    @implements("D4")
    async def save_kb(self, key: str, q: str, reply: AgentReply, tr: Trace) -> str | None:
        body = "\n".join(
            [
                f"**Вопрос:** {q}",
                "",
                reply.text,
                "",
                f"**Почему так:** {reply.reason}",
                "",
                "```sql",
                reply.sql or "",
                "```",
            ]
        )
        try:
            iid = await self.kb.save(
                key=key,
                title=q[:200],
                summary=reply.text[:500],
                body=body,
                tags=["agent", reply.level or "", *(r["code"] for r in reply.rules)],
            )
        except Exception as exc:  # the answer is already computed; a KB failure must not lose it
            tr.add("D4", "warn", f"не записано: {exc}")
            return None
        tr.add("D4", "ok", f"запись {iid}")
        return iid

    # ------------------------------------------------------------------ escalation and refusal
    async def _terminal(self, q: str, p: und.Parsed, tr: Trace, ctx: Context) -> AgentReply:
        if p.verdict == "refuse":
            return self._refuse(q, p, p.verdict_reason, p.rules, p.alternative, tr)
        return self._escalate(q, p, p.verdict_reason, p.rules, tr, ctx, alternative=p.alternative)

    @implements("E3")
    def _refuse(self, q: str, p: und.Parsed, reason: str, rules: list[str], alternative: str, tr: Trace) -> AgentReply:
        text = f"Не могу выполнить: {reason}." + (f" {alternative}" if alternative else "")
        tr.add("E3", "ok", reason)
        return AgentReply("refuse", text, reason, rules=self._rules(rules), alternative=alternative, parsed=p.as_dict())

    @implements("E1")
    def _escalate(
        self,
        q: str,
        p: und.Parsed,
        reason: str,
        rules: list[str],
        tr: Trace,
        ctx: Context,
        *,
        echo: str = "",
        alternative: str = "",
        result: QueryResult | None = None,
    ) -> AgentReply:
        package = {
            "question": q,
            "author_role": ctx.role,
            "channel": ctx.channel,
            "understood": echo or None,
            "parsed": p.as_dict(),
            "reason": reason,
            "rules": rules,
            "done": [f"{s.skill} {s.name}: {s.detail}" for s in tr.steps if s.status != "skip"],
            "partial_result": {"columns": result.columns, "rows": [[_jsonable(v) for v in r] for r in result.rows[:20]]}
            if result
            else None,
            "suggested_next_step": alternative or "проверить постановку и выбрать метод расчёта",
            "route_to": "аналитик проекта",
        }
        tr.add("E1", "ok", reason)
        text = (
            f"Передаю вопрос аналитику: {reason}."
            + (f" {alternative}" if alternative else "")
            + " Контекст и выполненные шаги приложены — заново объяснять не придётся."
        )
        return AgentReply(
            "escalate",
            text,
            reason,
            rules=self._rules(rules),
            escalation=package,
            alternative=alternative,
            echo=echo,
            parsed=p.as_dict(),
        )

    def _rules(self, codes: list[str]) -> list[dict[str, str]]:
        return [{"code": c, "title": self.pack.rule_title(c)} for c in dict.fromkeys(codes)]


@implements("D3")
def publish(reply: AgentReply, channel: str) -> str:
    """Plain-text message for chat channels; the web chat renders the structured reply itself."""
    slack = channel == "slack"  # Slack mrkdwn: *bold*, _italic_
    lines = [reply.text]
    if reply.clarify:
        lines += [f"Варианты: {', '.join(c['options'])}" for c in reply.clarify if c.get("options")]
    if reply.echo:
        lines.append(f"\n_{reply.echo}_" if slack else f"\n{reply.echo}")
    lines.append(f"\n{'*Почему так:*' if slack else 'Почему так:'} {reply.reason}")
    if slack and reply.rows and len(reply.rows) > 1:
        lines.append("Таблица и график — в веб-чате платформы.")
    return "\n".join(lines)
