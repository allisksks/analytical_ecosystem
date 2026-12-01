"""Weekly monitoring signals: every metric next to its expectation, not next to «yesterday».

The signal contract (what n8n, the agent and the UI read instead of charts), one row per metric:
layer, metric, week, fact, norm (8 previous full weeks), band 80%, deviation, absolute change, cumulative deviation
since the streak started, status, segments and the chain on the metric map.

Rules:
* norm = mean of the 8 previous full weeks; band 80% = norm ± 1.28·σ (at least ±2% so that a flat series is not
  «always outside»);
* watch = the last full week is outside the band; red = two weeks in a row outside, on the same side;
* cumulative deviation = Σ(fact − norm) over the weeks of the streak: it turns «−1.5% a week» into a visible number;
* immature weeks are skipped: a D7 metric uses only weeks whose cohorts are at least 7 days old;
* segments: for watch/red signals the same is computed per platform and traffic source, and the signal says whether
  all segments move the same way (a drift in one segment is diluted in the total);
* the chain: neighbours on the metric map with their own status and layer (mechanic → experience → outcome), so it is
  visible at which link the effect stopped. A correlation on the map is never presented as a cause.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from statistics import mean, pstdev
from typing import Any

from app.modules.agent import metric_map as mm
from app.modules.agent.knowledge import load_pack
from app.modules.agent.ports import QueryFailed, QueryRejected, SemanticQuery
from app.modules.agent.report import TABLE_DIMS

NORM_WEEKS = 8
Z80 = 1.2816
MIN_BAND = 0.02
HISTORY_WEEKS = NORM_WEEKS + 6
LOWER_IS_BETTER = {"cpi"}
# a budget decision, not a quality signal: a change is shown, but never counted as «worsened»
NEUTRAL = {"spend"}
SKIP = {"retention_curve", "events_count", "active_users"}
SEGMENT_DIMS = ("platform", "source")
LAYERS = ("mechanic", "experience", "outcome")


@dataclass
class Point:
    week: str
    value: float


@dataclass
class Signal:
    metric: str
    label: str
    layer: str
    week: str | None
    fact: float | None
    norm: float | None
    low: float | None
    high: float | None
    deviation: float | None  # relative, (fact - norm) / norm
    delta: float | None  # absolute, fact - norm
    cumulative: float = 0.0
    since: str | None = None
    weeks_outside: int = 0
    direction: str = ""  # up | down
    bad: bool = False
    status: str = "ok"  # ok | watch | red | no_data
    segments: list[dict[str, Any]] = field(default_factory=list)
    segments_consistent: bool | None = None
    chain: list[str] = field(default_factory=list)
    series: list[Point] = field(default_factory=list)
    trend_id: str | None = None
    trend_status: str | None = None
    suppressed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def maturity_days(metric: str) -> int:
    m = re.search(r"_d(\d+)$", metric)
    return int(m.group(1)) if m else 0


def last_full_week(today: date) -> date:
    """Monday of the last full week (Mon–Sun) before today."""
    this_monday = today - timedelta(days=today.weekday())
    return this_monday - timedelta(days=7)


def _num(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def evaluate(series: dict[date, float], fact_week: date, higher_is_better: bool = True) -> dict[str, Any]:
    """Norm, band and streak for the week `fact_week` of a weekly series (pure function, unit-tested)."""

    def band(week: date) -> tuple[float, float, float] | None:
        hist = [series[w] for w in (week - timedelta(days=7 * k) for k in range(1, NORM_WEEKS + 1)) if w in series]
        if len(hist) < 4:
            return None
        norm = mean(hist)
        half = max(Z80 * pstdev(hist), abs(norm) * MIN_BAND)
        return norm, norm - half, norm + half

    if fact_week not in series:
        return {"status": "no_data"}
    b = band(fact_week)
    if b is None:
        return {"status": "no_data"}
    norm, low, high = b
    fact = series[fact_week]
    side = 1 if fact > high else -1 if fact < low else 0
    out: dict[str, Any] = {
        "fact": fact,
        "norm": norm,
        "low": low,
        "high": high,
        "delta": fact - norm,
        "deviation": (fact - norm) / norm if norm else None,
        "direction": "up" if fact > norm else "down",
    }
    # streak: consecutive weeks outside the band on the same side, newest first
    streak, cumulative, since = 0, 0.0, None
    week = fact_week
    while side and week in series:
        bw = band(week)
        if bw is None:
            break
        n, lo, hi = bw
        s = 1 if series[week] > hi else -1 if series[week] < lo else 0
        if s != side:
            break
        streak += 1
        cumulative += series[week] - n
        since = week
        week -= timedelta(days=7)
    out.update(weeks_outside=streak, cumulative=cumulative, since=since.isoformat() if since else None)
    out["status"] = "red" if streak >= 2 else "watch" if streak == 1 else "ok"
    out["bad"] = bool(side) and ((side < 0) == higher_is_better)
    return out


class Monitor:
    def __init__(self, data: Any, doc: dict[str, Any], today: date | None = None, data_end: date | None = None) -> None:
        self.data = data  # DataPort: PlatformData in the API, DuckDBData in tests
        self.doc = doc
        self.today = today or date.today()
        self.week = last_full_week(self.today)
        self.data_end = data_end or self.today - timedelta(days=1)
        self.pack = load_pack()
        self.nodes = {n["id"]: n for n in doc.get("nodes", [])}

    def monitored(self) -> list[dict[str, Any]]:
        out, seen = [], set()
        for n in self.doc.get("nodes", []):
            ref = n.get("ref")
            if n.get("kind") == "metric" and ref in self.pack.metrics and ref not in SKIP and ref not in seen:
                seen.add(ref)
                out.append(n)
        return out

    async def _series(self, metric: str, dims: list[str] | None = None) -> dict[Any, dict[date, float]]:
        end = self.week + timedelta(days=6)
        try:
            res = await self.data.semantic(
                SemanticQuery(
                    [metric],
                    dims or [],
                    grain="week",
                    date_from=self.week - timedelta(days=7 * HISTORY_WEEKS),
                    date_to=end,
                )
            )
        except (QueryFailed, QueryRejected):
            return {}
        out: dict[Any, dict[date, float]] = {}
        for row in res.rows:
            week = row[0] if isinstance(row[0], date) else date.fromisoformat(str(row[0])[:10])
            key = tuple(row[1:-1]) if dims else ()
            v = _num(row[-1])
            if v is not None:
                out.setdefault(key, {})[week] = v
        return out

    def fact_week(self, metric: str) -> date:
        """The newest week whose cohorts are mature for this metric (a D7 metric needs 7 days after the week)."""
        week = self.week
        while week + timedelta(days=6 + maturity_days(metric)) > self.data_end:
            week -= timedelta(days=7)
        return week

    async def run(self) -> list[Signal]:
        signals: list[Signal] = []
        for node in self.monitored():
            metric = node["ref"]
            series = (await self._series(metric)).get((), {})
            fw = self.fact_week(metric)
            ev = evaluate(series, fw, metric not in LOWER_IS_BETTER)
            sig = Signal(
                metric=metric,
                label=node.get("label") or metric,
                layer=node.get("layer") or "",
                week=fw.isoformat(),
                fact=ev.get("fact"),
                norm=ev.get("norm"),
                low=ev.get("low"),
                high=ev.get("high"),
                deviation=ev.get("deviation"),
                delta=ev.get("delta"),
                cumulative=ev.get("cumulative", 0.0),
                since=ev.get("since"),
                weeks_outside=ev.get("weeks_outside", 0),
                direction=ev.get("direction", ""),
                bad=ev.get("bad", False) and metric not in NEUTRAL,
                status=ev["status"],
                series=[Point(w.isoformat(), v) for w, v in sorted(series.items()) if w <= fw][-NORM_WEEKS - 4 :],
            )
            if sig.status in ("watch", "red"):
                await self._segments(sig, fw)
            signals.append(sig)
        by_metric = {s.metric: s for s in signals}
        for s in signals:
            if s.status in ("watch", "red"):
                s.chain = self.chain(s, by_metric)
        order = {"red": 0, "watch": 1, "ok": 2, "no_data": 3}
        signals.sort(key=lambda s: (order[s.status], not s.bad, LAYERS.index(s.layer) if s.layer in LAYERS else 3))
        return signals

    async def _segments(self, sig: Signal, fw: date) -> None:
        table = self.pack.metrics[sig.metric].table
        dims = [d for d in SEGMENT_DIMS if d in TABLE_DIMS.get(table, ())]
        signs = []
        for dim in dims:
            for key, series in (await self._series(sig.metric, [dim])).items():
                ev = evaluate(series, fw, sig.metric not in LOWER_IS_BETTER)
                if ev.get("status") == "no_data" or ev.get("deviation") is None:
                    continue
                sig.segments.append(
                    {
                        "dimension": dim,
                        "value": key[0] if key else "",
                        "fact": ev["fact"],
                        "norm": ev["norm"],
                        "deviation": ev["deviation"],
                        "status": ev["status"],
                    }
                )
                signs.append(1 if ev["deviation"] > 0 else -1)
        sig.segments.sort(key=lambda x: -abs(x["deviation"]))
        sig.segments = sig.segments[:8]
        sig.segments_consistent = bool(signs) and (all(x > 0 for x in signs) or all(x < 0 for x in signs))

    def chain(self, sig: Signal, by_metric: dict[str, Signal]) -> list[str]:
        """Neighbours of the metric on the map, with their status: where the chain mechanic → experience → outcome
        moved and where it stopped."""
        out = []
        for step in mm.walk(self.doc, [sig.metric], depth=2, limit=6):
            other = by_metric.get(step.metric)
            state = (
                "нет данных"
                if other is None or other.status == "no_data"
                else "в норме"
                if other.status == "ok"
                else f"{'↑' if other.direction == 'up' else '↓'} вне нормы"
            )
            layer = LAYER_NAMES.get(other.layer, "") if other else ""
            out.append(f"{step.label}{f' ({layer})' if layer else ''}: {state} — {step.path[-1]}")
        return out


LAYER_NAMES = {"mechanic": "механика", "experience": "опыт игрока", "outcome": "итог"}


def summary(signals: list[Signal]) -> dict[str, int]:
    out = {"red": 0, "watch": 0, "ok": 0, "no_data": 0}
    for s in signals:
        if not s.suppressed:
            out[s.status] += 1
    return out
