"""Ports: what the agent needs from the outside world.

The engine sees only these interfaces. ``platform.py`` implements them on top of the platform services (query
guard, semantic layer, knowledge base, audit), ``offline.py`` on top of DuckDB and demo parquet files, so the same
engine runs inside the API, in the regression exam (F3) and in tests without a database server.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from app.modules.ai import prompts


class QueryRejected(Exception):
    """The query guard refused the SQL (write action, forbidden table, masked column…)."""


class QueryFailed(Exception):
    """The SQL is valid for the guard but failed on the data source."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    sql: str
    elapsed_ms: float = 0
    truncated: bool = False
    masked_columns: list[str] = field(default_factory=list)
    query_id: str | None = None


@dataclass
class SemanticQuery:
    metrics: list[str]
    dimensions: list[str] = field(default_factory=list)
    grain: str = "none"
    date_from: date | None = None
    date_to: date | None = None
    filters: dict[str, list[Any]] = field(default_factory=dict)
    limit: int = 5000


class DataPort(Protocol):
    dialect: str

    async def validate(self, sql: str) -> str:
        """Returns the SQL the source will execute; raises QueryRejected."""

    async def run(self, sql: str, *, limit: int = 5000, probe: bool = False) -> QueryResult:
        """Runs neutral (postgres-dialect) SQL; raises QueryRejected or QueryFailed."""

    async def semantic(self, q: SemanticQuery) -> QueryResult: ...

    async def schema(self) -> list[prompts.TableDoc]: ...

    async def experiments(self) -> list[str]: ...

    async def history_days(self) -> int: ...


@dataclass
class ReadyAnswer:
    id: str
    title: str
    summary: str
    created: str
    link: str = ""
    reply: dict[str, Any] | None = None  # the full earlier reply (rows, chart, SQL) when the journal has it


class KnowledgePort(Protocol):
    async def find(self, key: str) -> ReadyAnswer | None: ...

    async def save(self, *, key: str, title: str, summary: str, body: str, tags: list[str]) -> str | None: ...
