"""Offline ports: DuckDB over demo parquet files and an in-memory knowledge base.

Used by the regression exam (skill F3), by tests and by ``make demo-check``. The guard is a reduced version of the
platform query guard: one SELECT statement, no writes. The platform guard (masking, row filters) is exercised by the
API tests of the query module.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

from app.modules.agent.knowledge import load_pack
from app.modules.agent.ports import QueryFailed, QueryRejected, QueryResult, ReadyAnswer, SemanticQuery
from app.modules.ai import exam, prompts
from app.modules.semantic import compiler

WRITE_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Merge, exp.Command)


def guard(sql: str, dialect: str = "postgres") -> exp.Query:
    try:
        parsed = sqlglot.parse(sql, read=dialect)
    except sqlglot.errors.ParseError as exc:
        raise QueryFailed(f"SQL не разобран: {str(exc).splitlines()[0]}") from exc
    stmts = [p for p in parsed if p is not None]
    if len(stmts) != 1:
        raise QueryRejected("Разрешён ровно один запрос")
    tree = stmts[0]
    if any(isinstance(n, WRITE_NODES) for n in tree.walk()) or not isinstance(tree, exp.Query):
        raise QueryRejected("Разрешено только чтение данных (SELECT)")
    return tree


class DuckDBData:
    dialect = "duckdb"

    def __init__(self, data_dir: Path, app_id: str = "iron_shells") -> None:
        self.con = exam.connect(data_dir, app_id)
        self.app_id = app_id

    def _to_duck(self, sql: str) -> str:
        guard(sql)
        return sqlglot.transpile(sql, read="postgres", write="duckdb")[0]

    async def validate(self, sql: str) -> str:
        return self._to_duck(sql)

    async def source_sql(self, sql: str) -> tuple[str, str]:
        return "offline", self._to_duck(sql)

    async def run(self, sql: str, *, limit: int = 5000, probe: bool = False) -> QueryResult:
        duck = self._to_duck(sql)
        started = time.perf_counter()
        try:
            cur = self.con.execute(f"SELECT * FROM ({duck}) AS q LIMIT {int(limit) + 1}")
            rows = [list(r) for r in cur.fetchall()]
        except Exception as exc:
            raise QueryFailed(str(exc).splitlines()[0][:400]) from exc
        cols = [d[0] for d in cur.description or []]
        return QueryResult(cols, rows[:limit], duck, (time.perf_counter() - started) * 1000, len(rows) > limit)

    async def semantic(self, q: SemanticQuery) -> QueryResult:
        pack = load_pack()
        spec = compiler.SemanticSpec(
            metrics=[
                compiler.MetricDef(
                    m.key, m.table, m.time_column, m.expression, m.filters, m.maturity_days, m.default_dimensions
                )
                for m in (pack.metrics[k] for k in q.metrics)
            ],
            dimensions=[compiler.DimensionDef(k, pack.dimensions[k]) for k in q.dimensions],
            grain=q.grain,  # type: ignore[arg-type]
            date_from=q.date_from,
            date_to=q.date_to,
            filters=[compiler.Filter(k, "in", tuple(v)) for k, v in q.filters.items()],
            limit=q.limit,
        )
        cols = {
            t: {c[0] for c in self.con.execute(f"DESCRIBE {t}").fetchall()} for t in {m.table for m in spec.metrics}
        }
        groups = compiler.compile_spec(spec, "duckdb", cols)
        results = []
        started = time.perf_counter()
        for g in groups:
            try:
                cur = self.con.execute(g.sql)
            except Exception as exc:
                raise QueryFailed(str(exc).splitlines()[0][:400]) from exc
            results.append((g, [d[0] for d in cur.description or []], [list(r) for r in cur.fetchall()]))
        columns, rows = compiler.merge_results(spec, results)
        return QueryResult(columns, rows, ";\n".join(g.sql for g in groups), (time.perf_counter() - started) * 1000)

    async def schema(self) -> list[prompts.TableDoc]:
        return exam.table_docs(self.con)

    async def experiments(self) -> list[str]:
        try:
            return [
                r[0]
                for r in self.con.execute("SELECT DISTINCT experiment_key FROM ab_assignments ORDER BY 1").fetchall()
            ]
        except Exception:
            return []

    async def history_days(self) -> int:
        row = self.con.execute("SELECT MIN(event_date), MAX(event_date) FROM payments").fetchone()
        if not row or row[0] is None:
            return 0
        lo, hi = row
        return int((hi - lo).days) + 1 if isinstance(lo, date) else 0


class MemoryKnowledge:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}

    async def find(self, key: str) -> ReadyAnswer | None:
        it = self.items.get(key)
        if not it:
            return None
        return ReadyAnswer(it["id"], it["title"], it["summary"], it["created"])

    async def save(self, *, key: str, title: str, summary: str, body: str, tags: list[str]) -> str | None:
        iid = str(uuid.uuid4())
        self.items[key] = {
            "id": iid,
            "title": title,
            "summary": summary,
            "body": body,
            "tags": tags,
            "created": datetime.now(UTC).date().isoformat(),
        }
        return iid
