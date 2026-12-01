"""Every widget of every starter dashboard compiles and returns data on demo files (no database server)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from app.modules.agent.offline import DuckDBData
from app.modules.agent.ports import SemanticQuery
from app.modules.bi.service import FOLDERS, templates

TEMPLATES = templates()
WIDGETS = [(t["key"], w) for t in TEMPLATES if t.get("scope") != "portfolio" for w in t["widgets"]]


def test_every_template_is_in_a_known_folder() -> None:
    assert all(t.get("folder", "") in FOLDERS for t in TEMPLATES)
    folders = {t.get("folder") for t in TEMPLATES}
    assert {"periodic", "cohort", "monetisation", "version_comparison", "monitoring"} <= folders


@pytest.mark.parametrize(("tpl", "widget"), WIDGETS, ids=[f"{k}:{w['title']}" for k, w in WIDGETS])
async def test_widget_runs_on_demo_data(agent_data: Path, tpl: str, widget: dict) -> None:  # type: ignore[type-arg]
    spec = widget["spec"]
    data = DuckDBData(agent_data)
    res = await data.semantic(
        SemanticQuery(
            metrics=spec["metrics"],
            dimensions=spec.get("dimensions", []),
            grain=spec.get("grain", "none"),
            date_from=date.today() - timedelta(days=60),
            filters={f["dimension"]: f["values"] for f in spec.get("filters", [])},
        )
    )
    assert res.rows, f"{tpl}: «{widget['title']}» вернул пустой результат"
