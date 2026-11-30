"""The code implements exactly the skill graph of homework 1: same IDs, names, types and areas."""

from __future__ import annotations

import pytest

from app.modules.agent import passport  # imports every module that implements a skill
from app.modules.agent.skills import IMPLEMENTATIONS, SKILLS, implements, parse_graph


def test_graph_has_36_skills_in_6_areas() -> None:
    graph = parse_graph()
    assert len(graph) == 36
    assert len({area for area, _, _ in graph.values()}) == 6


def test_registry_matches_graph() -> None:
    graph = parse_graph()
    assert set(SKILLS) == set(graph)
    for sid, (area, name, kind) in graph.items():
        s = SKILLS[sid]
        assert (s.area, s.name, s.kind) == (area, name, kind), sid


def test_every_skill_is_implemented() -> None:
    assert sorted(set(SKILLS) - set(IMPLEMENTATIONS)) == []


def test_passport_names_implementation_of_every_skill() -> None:
    p = passport.passport()
    assert all(s["implementation"] for s in p["skills"])
    assert "## Навыки и где они реализованы" in passport.markdown()


def test_unknown_skill_is_rejected() -> None:
    with pytest.raises(KeyError):
        implements("Z9")
