"""Fixtures shared by the agent and monitoring API tests: fresh demo data (ending yesterday) and a project on it."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.modules.connectors.models import DataSource
from app.modules.connectors.service import refresh_catalog
from app.modules.semantic.service import install_pack
from tests.conftest import World


@pytest.fixture(scope="session")
def fresh_demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from scripts.generate_demo_data import generate

    out = tmp_path_factory.mktemp("agent-api-demo")
    generate(out, scale=0.05, days=91, end=date.today() - timedelta(days=1), seed=7)
    return out


@pytest.fixture
async def agent_world(world: World, fresh_demo: Path) -> dict[str, Any]:
    world.projects["alpha"].data_scope = {"app_id": ["iron_shells"]}
    src = DataSource(org_id=world.org.id, name="games", type="files", config={"path": str(fresh_demo)})
    world.db.add(src)
    await world.db.flush()
    await refresh_catalog(world.db, src)
    await install_pack(world.db, world.org.id, "gaming")
    await world.add_user("po", "product", ["beta"])
    await world.db.commit()
    return {"alpha": str(world.projects["alpha"].id), "beta": str(world.projects["beta"].id)}
