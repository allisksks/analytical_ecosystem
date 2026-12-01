"""Metric map (validation, walk) and the ad hoc report builder on demo data."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.modules.agent import metric_map as mm
from app.modules.agent.engine import Agent, Context
from app.modules.agent.offline import DuckDBData, MemoryKnowledge
from app.modules.agent.report import Builder, _layout


def test_default_map_is_valid_and_rooted_in_semantic_layer() -> None:
    doc = mm.validate(mm.default_map())
    assert len(doc["nodes"]) > 20 and len(doc["edges"]) > 20
    assert {n["kind"] for n in doc["nodes"]} >= {"metric", "event", "feature", "hypothesis"}


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ({"nodes": [{"id": "a", "kind": "metric", "ref": "no_such_metric"}], "edges": []}, "нет в семантическом слое"),
        ({"nodes": [{"id": "a", "kind": "planet"}], "edges": []}, "Неизвестный тип узла"),
        ({"nodes": [{"id": "a", "kind": "note"}], "edges": [{"source": "a", "target": "b"}]}, "несуществующему узлу"),
        (
            {
                "nodes": [{"id": "a", "kind": "note"}, {"id": "b", "kind": "note"}],
                "edges": [{"source": "a", "target": "b", "relation": "loves"}],
            },
            "Неизвестный тип связи",
        ),
    ],
)
def test_invalid_map_is_explained(bad: dict, message: str) -> None:  # type: ignore[type-arg]
    with pytest.raises(mm.MapError, match=message):
        mm.validate(bad)


def test_walk_follows_the_tree_and_explains_the_path() -> None:
    doc = mm.validate(mm.default_map())
    steps = mm.walk(doc, ["retention_d7"])
    assert [s.metric for s in steps][:2] == ["dau", "ltv_d7"]
    assert all(s.metric != "retention_d7" for s in steps)
    assert "Retention D7" in steps[0].explanation()


def test_lead_edit_changes_what_the_agent_digs() -> None:
    doc = mm.validate(
        {
            "nodes": [
                {"id": "r", "kind": "metric", "ref": "retention_d7"},
                {"id": "e", "kind": "event", "ref": "level_complete"},
                {"id": "s", "kind": "metric", "ref": "sessions_per_user"},
            ],
            "edges": [
                {"source": "e", "target": "r", "relation": "leading", "sign": "+"},
                {"source": "e", "target": "s", "relation": "measures", "sign": "+"},
            ],
        }
    )
    steps = mm.walk(doc, ["retention_d7"])
    assert [s.metric for s in steps] == ["sessions_per_user"]  # reached through the event, two levels deep
    assert steps[0].depth == 2 and "level_complete" in steps[0].explanation()


def test_anchors_follow_the_question() -> None:
    assert mm.anchors({"route": "template", "template": "retention_day_n", "params": {"retention_day": 1}}) == [
        "retention_d1"
    ]
    assert mm.anchors({"route": "semantic", "metrics": ["revenue"]}) == ["revenue"]
    assert mm.anchors({"route": "template", "template": "ab_srm"}) == []


async def test_report_for_a_retention_answer(agent_data: Path) -> None:
    data = DuckDBData(agent_data)
    reply = await Agent(data, MemoryKnowledge()).ask(
        Context("Какой retention седьмого дня по когортам за последний месяц?")
    )
    b = Builder(data)
    await b.build(reply.text, reply.as_dict(), reply.parsed, mm.validate(mm.default_map()))
    titles = [w["title"] for w in b.widgets]
    assert titles[0].startswith("Ответ") and b.widgets[0]["mode"] == "sql"
    assert any("по платформам" in t for t in titles)
    assert b.labels and all(w["observation"] for w in b.widgets)
    related = [w for w in b.widgets if "связанная метрика" in w["title"]]
    assert related and related[0]["observation"].startswith("Связь по карте метрик")
    _layout(b.widgets)
    assert b.widgets[0]["layout"] == {"x": 0, "y": 0, "w": 12, "h": 4}
    assert all(0 <= w["layout"]["x"] < 12 for w in b.widgets)


async def test_report_for_a_semantic_answer(agent_data: Path) -> None:
    data = DuckDBData(agent_data)
    reply = await Agent(data, MemoryKnowledge()).ask(Context("Топ-5 стран по выручке за последние 30 дней"))
    b = Builder(data)
    await b.build(reply.text, reply.as_dict(), reply.parsed, mm.validate(mm.default_map()))
    assert b.widgets[0]["spec"]["metrics"] == ["revenue"] and b.widgets[0]["spec"]["dimensions"] == ["country"]
    assert {"Выручка от покупок", "Рекламная выручка"} & set(b.labels)
