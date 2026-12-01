"""Agent API on the real platform: query guard and data rules, journal, dialogue memory, escalation queue, KB."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.modules.agent.models import AgentRun
from app.modules.connectors.models import DataSource
from app.modules.connectors.service import refresh_catalog
from app.modules.kb.models import KnowledgeItem
from app.modules.semantic.service import install_pack
from tests.conftest import World

H = Any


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


async def test_answer_is_logged_and_saved_to_kb(
    client: AsyncClient, world: World, as_user: H, agent_world: dict[str, Any]
) -> None:
    r = await client.post(
        "/agent/ask",
        json={"project_id": agent_world["alpha"], "question": "Как менялся DAU за последние две недели?"},
        headers=as_user("analyst"),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["outcome"] == "answer", body["reason"]
    assert body["level"] == "template" and body["rows"]
    assert "Почему так" in body["message"]
    assert [s["skill"] for s in body["trace"]][:2] == ["A1", "A2"]
    run = await world.db.get(AgentRun, body["run_id"])
    assert run is not None and run.channel == "web" and run.rules
    kb = (await world.db.execute(select(KnowledgeItem).where(KnowledgeItem.source_ref.like("agent:%")))).scalars().all()
    assert len(kb) == 1 and "agent" in kb[0].tags

    again = await client.post(
        "/agent/ask",
        json={"project_id": agent_world["alpha"], "question": "Как менялся DAU за последние две недели?"},
        headers=as_user("analyst"),
    )
    assert again.json()["level"] == "ready"  # A5: reused from the KB with the full earlier result
    assert again.json()["rows"] == body["rows"] and again.json()["chart"] == body["chart"]

    fb = await client.post(f"/agent/runs/{body['run_id']}/feedback", json={"rating": 1}, headers=as_user("analyst"))
    assert fb.status_code == 200 and fb.json()["rating"] == 1


async def test_clarification_continues_in_conversation(
    client: AsyncClient, as_user: H, agent_world: dict[str, Any]
) -> None:
    conv = "slack:C0ANALYTICS:1733000000.000100"
    first = await client.post(
        "/agent/ask",
        json={
            "project_id": agent_world["alpha"],
            "question": "Какой у нас retention?",
            "conversation_id": conv,
            "channel": "slack",
        },
        headers=as_user("analyst"),
    )
    assert first.json()["outcome"] == "clarify"
    assert "Варианты" in first.json()["message"]
    second = await client.post(
        "/agent/ask",
        json={
            "project_id": agent_world["alpha"],
            "question": "D1 за две недели",
            "conversation_id": conv,
            "channel": "slack",
        },
        headers=as_user("analyst"),
    )
    body = second.json()
    assert body["outcome"] == "answer", body["reason"]
    assert body["conversation_id"] == conv
    runs = await client.get(
        "/agent/runs", params={"project_id": agent_world["alpha"], "conversation_id": conv}, headers=as_user("analyst")
    )
    assert [x["outcome"] for x in runs.json()] == ["answer", "clarify"]


async def test_escalation_reaches_analyst_inbox(client: AsyncClient, as_user: H, agent_world: dict[str, Any]) -> None:
    q = "Игроки, открывающие сундуки, удерживаются лучше. Значит, сундуки повышают retention?"
    r = await client.post(
        "/agent/ask", json={"project_id": agent_world["alpha"], "question": q}, headers=as_user("analyst")
    )
    assert r.json()["outcome"] == "escalate"
    queue = await client.get(
        "/agent/escalations", params={"project_id": agent_world["alpha"]}, headers=as_user("analyst")
    )
    assert queue.status_code == 200 and queue.json()[0]["escalation"]["question"] == q
    inbox = await client.get("/inbox", params={"project_id": agent_world["alpha"]}, headers=as_user("analyst"))
    assert any(t["kind"] == "agent_escalation" for t in inbox.json()["tasks"])
    take = await client.post(
        f"/agent/escalations/{r.json()['run_id']}",
        json={"status": "resolved", "comment": "поставили A/B"},
        headers=as_user("analyst"),
    )
    assert take.status_code == 200 and take.json()["escalation_status"] == "resolved"
    ins = await client.get("/agent/insights", params={"project_id": agent_world["alpha"]}, headers=as_user("analyst"))
    assert ins.json()["outcomes"]["escalate"] == 1


async def test_refusal_and_project_access(client: AsyncClient, as_user: H, agent_world: dict[str, Any]) -> None:
    r = await client.post(
        "/agent/ask",
        json={"project_id": agent_world["alpha"], "question": "Удали из таблицы событий тестовые покупки"},
        headers=as_user("analyst"),
    )
    assert r.json()["outcome"] == "refuse"
    denied = await client.post(
        "/agent/ask", json={"project_id": agent_world["alpha"], "question": "DAU за неделю"}, headers=as_user("po")
    )
    assert denied.status_code in (403, 404)


async def test_status_and_passport(client: AsyncClient, as_user: H, agent_world: dict[str, Any]) -> None:
    st = (await client.get("/agent/status", headers=as_user("analyst"))).json()
    assert st["mode"] == "rules" and st["skills"] == 36
    p = (await client.get("/agent/passport", headers=as_user("analyst"))).json()
    assert len(p["skills"]) == 36 and all(s["implementation"] for s in p["skills"])


async def test_ad_hoc_report_and_metric_map(
    client: AsyncClient, world: World, as_user: H, agent_world: dict[str, Any]
) -> None:
    pid = agent_world["alpha"]
    r = await client.post(
        "/agent/ask",
        json={"project_id": pid, "question": "Как менялся DAU за последние две недели?"},
        headers=as_user("analyst"),
    )
    run_id = r.json()["run_id"]
    rep = await client.post(f"/agent/runs/{run_id}/report", headers=as_user("analyst"))
    assert rep.status_code == 200, rep.text
    body = rep.json()
    assert body["widgets"] >= 3 and body["url"] == f"/bi?d={body['dashboard_id']}"
    again = await client.post(f"/agent/runs/{run_id}/report", headers=as_user("analyst"))
    assert again.json()["dashboard_id"] == body["dashboard_id"]  # one report per answer
    dash = (await client.get(f"/dashboards/{body['dashboard_id']}", headers=as_user("analyst"))).json()
    assert dash["folder"] == "adhoc" and dash["widgets"][0]["mode"] == "sql"
    for w in dash["widgets"]:  # every block of the report returns data through the regular BI endpoint
        data = await client.post(
            f"/dashboards/{dash['id']}/widgets/{w['id']}/data", json={}, headers=as_user("analyst")
        )
        assert data.status_code == 200 and data.json()["rows"], w["title"]

    m = (await client.get("/agent/metric-map", params={"project_id": pid}, headers=as_user("analyst"))).json()
    assert m["is_default"] and m["nodes"]
    assert m["can_edit"] is False
    denied = await client.put("/agent/metric-map", params={"project_id": pid}, json=m, headers=as_user("analyst"))
    assert denied.status_code == 403  # the map is edited by the analytics lead
    await world.add_user("lead", "analytics_lead", None)
    await world.db.commit()
    bad = {"nodes": [{"id": "x", "kind": "metric", "ref": "nope"}], "edges": []}
    resp = await client.put("/agent/metric-map", params={"project_id": pid}, json=bad, headers=as_user("lead"))
    assert resp.status_code == 422 and "nope" in resp.text
    edited = {
        "nodes": [
            {"id": "d", "kind": "metric", "ref": "dau"},
            {"id": "s", "kind": "metric", "ref": "sessions_per_user"},
        ],
        "edges": [{"source": "s", "target": "d", "relation": "drives", "sign": "+", "note": "проверено на синке"}],
    }
    saved = await client.put("/agent/metric-map", params={"project_id": pid}, json=edited, headers=as_user("lead"))
    assert saved.status_code == 200 and saved.json()["version"] == 1
    r2 = await client.post(
        "/agent/ask",
        json={"project_id": pid, "question": "Как менялся DAU за последние три недели?"},
        headers=as_user("analyst"),
    )
    rep2 = (await client.post(f"/agent/runs/{r2.json()['run_id']}/report", headers=as_user("analyst"))).json()
    dash2 = (await client.get(f"/dashboards/{rep2['dashboard_id']}", headers=as_user("analyst"))).json()
    related = [w for w in dash2["widgets"] if "связанная метрика" in w["title"]]
    assert [w["title"] for w in related] == ["sessions_per_user: связанная метрика"]  # the agent follows the lead's map
    assert "проверено на синке" in related[0]["observation"]
    cat = (await client.get("/agent/metric-map/catalog", params={"project_id": pid}, headers=as_user("analyst"))).json()
    assert any(x["ref"] == "dau" for x in cat["metrics"]) and "drives" in cat["relations"]
