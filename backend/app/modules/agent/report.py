"""Ad hoc report: the agent turns an answer into an ordinary BI dashboard in the «Ad hoc» folder.

Part of skills D2 (visualisation in the BI module) and E5 (follow-up questions answered in advance). The report has:
1. the answer itself — the approved template or the semantic query the agent used;
2. the root metric over time and by platform / traffic source;
3. related metrics found by walking the metric map from the root (metric_map.walk), each signed with the path.

Every widget is a live semantic or SQL block, so the report refreshes and filters like any dashboard. Observations
under widgets are built from the data by code (engine.facts), so their numbers are the numbers of the chart.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.agent import metric_map as mm
from app.modules.agent.engine import facts
from app.modules.agent.knowledge import load_pack
from app.modules.agent.models import AgentRun, MetricMap
from app.modules.agent.ports import QueryFailed, QueryRejected, SemanticQuery
from app.modules.bi.models import Dashboard, Widget
from app.modules.iam.models import Project
from app.modules.iam.policy import Principal

AUTHOR = "ИИ-агент"
FOLDER = "adhoc"
# dimensions each mart can be cut by (a dimension missing in the table would make the widget fail)
TABLE_DIMS: dict[str, tuple[str, ...]] = {
    "mart_monetisation": ("platform", "country", "source"),
    "mart_retention": ("platform", "country", "source", "app_version"),
    "mart_ua": ("source", "country", "campaign"),
    "payments": ("platform", "country", "app_version", "product_id"),
    "events": ("platform", "country", "source", "app_version"),
}
WEEKLY = {"retention_d1", "retention_d7", "retention_d30", "ltv_d7", "roas_d7", "cohort_size", "cpi", "spend"}
PERIOD_DAYS = 30


async def load_map(db: AsyncSession, principal: Principal, project: Project) -> dict[str, Any]:
    row = (
        await db.execute(
            select(MetricMap).where(MetricMap.org_id == principal.org_id, MetricMap.project_id == project.id)
        )
    ).scalar_one_or_none()
    return {"nodes": row.nodes, "edges": row.edges} if row else mm.validate(mm.default_map())


def _grain(metric: str) -> str:
    return "week" if metric in WEEKLY else "day"


def _dims_for(metric: str) -> tuple[str, ...]:
    m = load_pack().metrics.get(metric)
    return TABLE_DIMS.get(m.table, ()) if m else ()


class Builder:
    def __init__(self, data: Any, today: date | None = None) -> None:
        self.data = data  # DataPort: PlatformData in the API, DuckDBData in tests
        self.today = today or date.today()
        self.widgets: list[dict[str, Any]] = []
        self.labels: list[str] = []

    async def _observe(
        self, metrics: list[str], dims: list[str], grain: str, filters: dict[str, list[Any]]
    ) -> str | None:
        try:
            res = await self.data.semantic(
                SemanticQuery(
                    metrics, dims, grain=grain, date_from=self.today - timedelta(days=PERIOD_DAYS), filters=filters
                )
            )
        except (QueryFailed, QueryRejected):
            return None
        if not res.rows:
            return None
        return " ".join(facts(res.columns, res.rows))

    async def semantic(
        self,
        title: str,
        viz: str,
        metrics: list[str],
        dims: list[str] | None = None,
        grain: str = "none",
        filters: dict[str, list[Any]] | None = None,
        why: str = "",
    ) -> bool:
        dims, filters = dims or [], filters or {}
        obs = await self._observe(metrics, dims, grain, filters)
        if obs is None:
            return False  # a widget that has no data or fails is not added: the report shows only what works
        spec: dict[str, Any] = {"metrics": metrics}
        if dims:
            spec["dimensions"] = dims
        if grain != "none":
            spec["grain"] = grain
        if filters:
            spec["filters"] = [{"dimension": k, "op": "in", "values": v} for k, v in filters.items()]
        self.widgets.append(
            {
                "title": title,
                "viz": viz,
                "mode": "semantic",
                "spec": spec,
                "observation": (why + "\n\n" if why else "") + obs,
            }
        )
        return True

    async def build(self, question: str, reply: dict[str, Any], parsed: dict[str, Any], doc: dict[str, Any]) -> None:
        pack = load_pack()
        route, tpl = parsed.get("route"), parsed.get("template")
        main_metric: str | None = None
        # 1. the answer
        if route == "template" and tpl in pack.templates:
            sql = pack.templates[tpl].render(parsed.get("params") or {})
            source, native = await self.data.source_sql(sql)
            chart = reply.get("chart") or {}
            rows = reply.get("rows") or []
            summary = pack.templates[tpl].summary
            # the full result as a table: all columns stay visible (e.g. paying share AND ARPU of a price test, Q-04)
            self.widgets.append(
                {
                    "title": f"Ответ: {summary}"[:200],
                    "viz": "table",
                    "mode": "sql",
                    "spec": {"source_id": source, "sql": native},
                    "observation": (reply.get("text") or "")[:1200],
                    "wide": True,
                }
            )
            # and the key column as a chart: only x and the chart columns, so scales do not mix
            x, ys = chart.get("x"), [c for c in chart.get("y") or [] if c]
            if len(rows) > 1 and x and ys and chart.get("type") in ("line", "bar"):
                cols = ", ".join(f'"{c}"' for c in [x, *ys])
                self.widgets.append(
                    {
                        "title": f"{', '.join(ys)} — {summary.lower()}"[:200],
                        "viz": chart["type"],
                        "mode": "sql",
                        "spec": {"source_id": source, "sql": f'SELECT {cols} FROM ({native}) AS q ORDER BY "{x}"'},
                        "observation": " ".join(
                            facts([x, *ys], [[r[reply["columns"].index(c)] for c in [x, *ys]] for r in rows])
                        ),
                        "wide": True,
                    }
                )
        elif route == "semantic" and parsed.get("metrics"):
            main_metric = parsed["metrics"][0]
            dims = parsed.get("dimensions") or []
            await self.semantic(
                f"Ответ: {question}"[:200],
                "bar" if dims else "line",
                parsed["metrics"],
                dims,
                "none" if dims else _grain(main_metric),
                parsed.get("filters") or {},
            )
            if self.widgets:
                self.widgets[-1]["wide"] = True
        elif route == "decomposition" and parsed.get("metrics"):
            main_metric = parsed["metrics"][0]
            name = pack.metrics[main_metric].name if main_metric in pack.metrics else main_metric
            for dim, label in (("platform", "платформам"), ("source", "источникам"), ("country", "странам")):
                if dim in _dims_for(main_metric):
                    await self.semantic(
                        f"{name} по {label}",
                        "bar",
                        [main_metric],
                        [dim],
                        "week",
                        parsed.get("filters") or {},
                        why="Разложение показывает, где изменилось; причина — гипотеза для проверки (MET-17).",
                    )
        # 2. the root metric: trend and cuts
        roots = mm.anchors(parsed)
        for m in roots[:2]:
            if m not in pack.metrics:
                continue
            name = pack.metrics[m].name
            if m != main_metric:
                await self.semantic(f"{name}: динамика", "line", [m], grain=_grain(m))
            for dim, label in (("platform", "платформам"), ("source", "источникам трафика")):
                if dim in _dims_for(m) and len(self.widgets) < 6:
                    await self.semantic(f"{name} по {label}", "bar", [m], [dim])
        # 3. related metrics from the metric map
        for step in mm.walk(doc, roots, depth=2, limit=4):
            if step.metric not in pack.metrics:
                continue
            if await self.semantic(
                f"{step.label}: связанная метрика",
                "line",
                [step.metric],
                grain=_grain(step.metric),
                why=step.explanation(),
            ):
                self.labels.append(step.label)


def _layout(widgets: list[dict[str, Any]]) -> None:
    y, col = 0, 0
    for w in widgets:
        if w.pop("wide", False):
            if col:
                y, col = y + 4, 0
            w["layout"] = {"x": 0, "y": y, "w": 12, "h": 4}
            y += 4
            continue
        w["layout"] = {"x": col, "y": y, "w": 6, "h": 4}
        col += 6
        if col >= 12:
            y, col = y + 4, 0


async def create_report(
    db: AsyncSession, principal: Principal, project: Project, run: AgentRun, data: Any
) -> Dashboard:
    existing = (run.reply or {}).get("report") or {}
    if existing.get("dashboard_id"):
        dash = await db.get(Dashboard, existing["dashboard_id"])
        if dash is not None:
            return dash
    b = Builder(data)
    await b.build(run.question, run.reply or {}, run.parsed or {}, await load_map(db, principal, project))
    _layout(b.widgets)
    pos = await db.scalar(
        select(func.coalesce(func.max(Dashboard.position), 0) + 1).where(
            Dashboard.org_id == principal.org_id, Dashboard.project_id == project.id
        )
    )
    deep = f" Углубление по карте метрик: {', '.join(b.labels)}." if b.labels else ""
    dash = Dashboard(
        org_id=principal.org_id,
        project_id=project.id,
        title=run.question[:200],
        description=(
            # only the answer itself; rule notes of the reply stay in the observation of the main block
            f"{((run.reply or {}).get('text') or '').split(chr(10) * 2)[0][:400]}\n\n"
            f"Собрано ИИ-агентом {datetime.now(UTC):%d.%m.%Y}: ответ, разрезы ключевой метрики и связанные метрики.{deep} "
            "Причины не утверждаются — это гипотезы для проверки (MET-17)."
        ),
        folder=FOLDER,
        template_key="agent",
        owner_id=principal.id if principal.kind == "user" else None,
        position=pos or 0,
        filters={"period_days": PERIOD_DAYS},
        widgets=[],
    )
    for i, w in enumerate(b.widgets):
        dash.widgets.append(
            Widget(
                title=w["title"],
                viz=w["viz"],
                mode=w["mode"],
                spec=w["spec"],
                layout=w["layout"],
                settings={},
                position=i,
                observation=w["observation"],
                observation_author=AUTHOR,
                observation_is_ai_draft=True,
            )
        )
    db.add(dash)
    await db.flush()
    run.reply = {**(run.reply or {}), "report": {"dashboard_id": str(dash.id), "title": dash.title}}
    return dash
