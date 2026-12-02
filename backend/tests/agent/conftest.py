"""Agent tests run without PostgreSQL: the engine talks to DuckDB over demo parquet files (offline ports)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest


@pytest.fixture(scope="session", autouse=True)
async def _database() -> None:  # overrides the root fixture: no database server needed
    return None


@pytest.fixture(scope="session")
def agent_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Fresh demo data ending yesterday: templates count periods back from CURRENT_DATE."""
    from scripts.generate_demo_data import generate

    out = tmp_path_factory.mktemp("agent-demo")
    generate(out, scale=0.12, days=91, end=date.today() - timedelta(days=1), seed=42)
    return out


@pytest.fixture(scope="session")
def monitor_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Bigger demo data for the monitoring checks: channels and cohorts must be large enough to be judged at all."""
    from scripts.generate_demo_data import generate

    out = tmp_path_factory.mktemp("monitor-demo")
    generate(out, scale=0.6, days=91, end=date.today() - timedelta(days=1), seed=42)
    return out
