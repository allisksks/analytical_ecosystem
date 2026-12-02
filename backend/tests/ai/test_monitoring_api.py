"""Monitoring API on the real platform: run, digest for n8n, trend registry, decisions and permissions."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

from tests.conftest import World

H = Any


async def test_run_registry_and_decision(
    client: AsyncClient, world: World, as_user: H, agent_world: dict[str, Any]
) -> None:
    pid = agent_world["alpha"]
    r = await client.post("/monitoring/run", params={"project_id": pid}, headers=as_user("analyst"))
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["signals"] and sum(run["summary"].values()) == len(run["signals"])
    flagged = [s for s in run["signals"] if s["status"] in ("watch", "red")]
    assert flagged and all(s["trend_id"] for s in flagged)

    trends = (await client.get("/monitoring/trends", params={"project_id": pid}, headers=as_user("analyst"))).json()
    assert {t["id"] for t in trends} >= {s["trend_id"] for s in flagged}

    # the lead closes one streak as seasonal: the next run does not raise it again
    target = flagged[0]
    dec = await client.post(
        f"/monitoring/trends/{target['trend_id']}",
        json={"status": "closed", "resolution": "seasonal", "note": "сезонный рост"},
        headers=as_user("analyst"),
    )
    assert dec.status_code == 200 and dec.json()["resolution"] == "seasonal"
    digest = (
        await client.post(
            "/monitoring/digest", params={"project_id": pid, "base_url": "https://x"}, headers=as_user("analyst")
        )
    ).json()
    shown = {s["metric"] for s in digest["worse"] + digest["better"]}
    assert target["metric"] not in shown
    assert digest["link"] == "https://x/monitoring"
    latest = (await client.get("/monitoring/latest", params={"project_id": pid}, headers=as_user("analyst"))).json()
    assert latest["trigger"] == "schedule"


async def test_product_sees_but_does_not_decide(
    client: AsyncClient,
    world: World,
    as_user: H,
    agent_world: dict[str, Any],
) -> None:
    await world.add_user("prod", "product", ["alpha"])
    await world.db.commit()
    pid = agent_world["alpha"]
    run = (await client.post("/monitoring/run", params={"project_id": pid}, headers=as_user("prod"))).json()
    flagged = [s for s in run["signals"] if s.get("trend_id")]
    assert flagged
    r = await client.post(
        f"/monitoring/trends/{flagged[0]['trend_id']}", json={"status": "watching"}, headers=as_user("prod")
    )
    assert r.status_code == 403


async def test_daily_checks_in_the_run_and_the_next_day_is_quiet(
    client: AsyncClient, world: World, as_user: H, agent_world: dict[str, Any]
) -> None:
    pid = agent_world["alpha"]
    first = (await client.post("/monitoring/run", params={"project_id": pid}, headers=as_user("analyst"))).json()
    ids = [c["id"] for c in first["checks"]]
    assert ids == ["ua_cohorts", "data_flow", "matchmaking"]
    assert all(c["rules"] and c["measured"] for c in first["checks"])  # silence is credible: what was measured is shown
    assert first["summary"]["check_no_data"] == 0

    # a daily digest: findings of the first run are news, the same findings the next day are "still going"
    d1 = (
        await client.post("/monitoring/digest", params={"project_id": pid, "mode": "daily"}, headers=as_user("analyst"))
    ).json()
    d2 = (
        await client.post("/monitoring/digest", params={"project_id": pid, "mode": "daily"}, headers=as_user("analyst"))
    ).json()
    assert d1["mode"] == "daily" and d2["mode"] == "daily"
    red2 = [a for a in d2["alerts"] if a["level"] == "red"]
    yellow2 = [a for a in d2["alerts"] if a["level"] == "yellow"]
    assert all(not a["new"] for a in red2)  # reds are repeated every day, but no longer marked as news
    assert yellow2 == []  # yellows seen in the previous run stay quiet
    assert d2["silent"] is (not red2)
    weekly = (await client.post("/monitoring/digest", params={"project_id": pid}, headers=as_user("analyst"))).json()
    assert weekly["checks"] and weekly["silent"] is False


async def test_latest_digest_does_not_rerun_the_check(
    client: AsyncClient, world: World, as_user: H, agent_world: dict[str, Any]
) -> None:
    pid = agent_world["alpha"]
    none_yet = await client.get("/monitoring/digest/latest", params={"project_id": pid}, headers=as_user("analyst"))
    assert none_yet.status_code == 404
    drafted = (
        await client.post(
            "/monitoring/digest", params={"project_id": pid, "mode": "weekly"}, headers=as_user("analyst")
        )
    ).json()
    published = (
        await client.get(
            "/monitoring/digest/latest", params={"project_id": pid, "base_url": "https://x"}, headers=as_user("analyst")
        )
    ).json()
    assert published["week"] == drafted["week"] and published["summary"] == drafted["summary"]
    assert [c["id"] for c in published["checks"]] == [c["id"] for c in drafted["checks"]]
    runs = (await client.get("/monitoring/latest", params={"project_id": pid}, headers=as_user("analyst"))).json()
    assert runs["id"]  # the approval link read the stored run; it did not create a new one
