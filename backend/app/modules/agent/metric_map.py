"""Metric map: how metrics, events, features and hypotheses relate. The analytics lead edits it, the agent walks it.

The map is a graph; the agent treats it as a tree rooted at the metric of the question and walks it breadth-first
(up to two levels): every metric met on the way becomes a widget of the ad hoc report, signed with the path that
led there («Retention D7 → DAU: влияет, +»). So the lead decides how the agent digs, and every extra widget is
explainable. Correlations are followed but never presented as causes (MET-06, MET-17).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

import yaml

from app.modules.agent.knowledge import PACK_DIR, load_pack

KINDS = ("metric", "event", "feature", "hypothesis", "note")
# where a node sits in the chain «mechanic → experience of the player → outcome» (monitoring reads it)
LAYERS = ("", "mechanic", "experience", "outcome")
RELATIONS = {
    "drives": "влияет на",
    "part_of": "входит в",
    "leading": "ведущий индикатор для",
    "measures": "измеряет",
    "correlates": "связано с (не причина)",
}
SIGNS = ("+", "-", "?")
# when several neighbours compete for a place in the report, stronger relations go first
RELATION_ORDER = {"part_of": 0, "drives": 1, "leading": 2, "measures": 3, "correlates": 4}

# which semantic metrics an approved template is about: the roots of the walk
TEMPLATE_ANCHORS: dict[str, tuple[str, ...]] = {
    "retention_day_n": ("retention_d7",),
    "dau": ("dau",),
    "sessions_per_user": ("sessions_per_user",),
    "iap_arpu": ("arppu", "payer_conversion"),
    "ad_arpu": ("ad_revenue",),
    "levels_funnel": ("retention_d1",),
    "tutorial_funnel": ("retention_d1",),
    "ua_roas": ("roas_d7",),
    "ab_retention": ("retention_d7",),
    "ab_monetisation": ("payer_conversion", "arppu"),
    "payments_summary": ("revenue", "purchases"),
    "tracking_health": ("purchases",),
    "cohort_definition": ("cohort_size",),
}
RETENTION_BY_DAY = {1: "retention_d1", 7: "retention_d7", 30: "retention_d30"}


class MapError(ValueError):
    pass


@dataclass
class Step:
    """A metric reached from the root, with the path that explains why it is in the report."""

    metric: str
    label: str
    depth: int
    path: list[str] = field(default_factory=list)  # human-readable hops
    notes: list[str] = field(default_factory=list)

    def explanation(self) -> str:
        text = "Связь по карте метрик: " + "; ".join(self.path)
        return text + (". " + " ".join(self.notes) if self.notes else "")


def default_map() -> dict[str, Any]:
    data = yaml.safe_load((PACK_DIR / "metric_map.yaml").read_text(encoding="utf-8"))
    edges = [{"id": f"e{i}", **e} for i, e in enumerate(data.get("edges", []))]
    return {"nodes": data.get("nodes", []), "edges": edges}


def validate(doc: dict[str, Any], metric_keys: set[str] | None = None) -> dict[str, Any]:
    """Normalises the map; raises MapError with a message the lead can act on."""
    metric_keys = metric_keys if metric_keys is not None else set(load_pack().metrics)
    nodes, ids = [], set()
    for n in doc.get("nodes", []):
        nid = str(n.get("id") or "").strip()
        if not nid or nid in ids:
            raise MapError(f"У узла нет id или он повторяется: «{nid}»")
        kind = n.get("kind")
        if kind not in KINDS:
            raise MapError(f"Неизвестный тип узла «{kind}» у «{nid}»")
        if kind == "metric" and n.get("ref") not in metric_keys:
            raise MapError(f"Метрики «{n.get('ref')}» нет в семантическом слое (узел «{n.get('label') or nid}»)")
        ids.add(nid)
        nodes.append(
            {
                "id": nid,
                "kind": kind,
                "ref": n.get("ref") or "",
                "label": str(n.get("label") or n.get("ref") or nid)[:120],
                "x": float(n.get("x") or 0),
                "y": float(n.get("y") or 0),
                "note": str(n.get("note") or "")[:1000],
                "layer": n.get("layer") if n.get("layer") in LAYERS else "",
            }
        )
    edges, seen = [], set()
    for i, e in enumerate(doc.get("edges", [])):
        src, dst = e.get("source"), e.get("target")
        if src not in ids or dst not in ids:
            raise MapError(f"Связь ведёт к несуществующему узлу: {src} → {dst}")
        if src == dst:
            raise MapError(f"Связь узла с самим собой: {src}")
        rel = e.get("relation") or "drives"
        if rel not in RELATIONS:
            raise MapError(f"Неизвестный тип связи «{rel}»")
        sign = e.get("sign") or "?"
        if sign not in SIGNS:
            raise MapError(f"Знак связи должен быть +, - или ?, а не «{sign}»")
        if (src, dst, rel) in seen:
            continue
        seen.add((src, dst, rel))
        edges.append(
            {
                "id": str(e.get("id") or f"e{i}"),
                "source": src,
                "target": dst,
                "relation": rel,
                "sign": sign,
                "note": str(e.get("note") or "")[:1000],
            }
        )
    return {"nodes": nodes, "edges": edges}


def anchors(parsed: dict[str, Any]) -> list[str]:
    """Roots of the walk: the semantic metrics the answered question is about."""
    if parsed.get("route") in ("semantic", "decomposition"):
        return list(parsed.get("metrics") or [])
    tpl = parsed.get("template")
    if tpl == "retention_day_n":
        day = int((parsed.get("params") or {}).get("retention_day") or 7)
        return [RETENTION_BY_DAY.get(day, "retention_d7")]
    return list(TEMPLATE_ANCHORS.get(tpl or "", ()))


def walk(doc: dict[str, Any], roots: list[str], *, depth: int = 2, limit: int = 4) -> list[Step]:
    """Breadth-first walk from the root metrics over the map in both directions.

    Events, features and hypotheses are passed through (they explain the path) but only metrics are returned,
    because only metrics can be drawn from the semantic layer.
    """
    nodes = {n["id"]: n for n in doc.get("nodes", [])}
    by_metric = {n["ref"]: n["id"] for n in nodes.values() if n["kind"] == "metric"}
    adj: dict[str, list[tuple[int, str, str]]] = {nid: [] for nid in nodes}
    for e in sorted(doc.get("edges", []), key=lambda e: RELATION_ORDER.get(e["relation"], 9)):
        a, b = nodes[e["source"]]["label"], nodes[e["target"]]["label"]
        hop = f"{a} {RELATIONS[e['relation']]} {b} ({e['sign']})"
        adj[e["source"]].append(
            (RELATION_ORDER.get(e["relation"], 9), e["target"], hop + (f" — {e['note']}" if e["note"] else ""))
        )
        adj[e["target"]].append(
            (RELATION_ORDER.get(e["relation"], 9), e["source"], hop + (f" — {e['note']}" if e["note"] else ""))
        )
    start = [by_metric[m] for m in roots if m in by_metric]
    seen = set(start)
    queue: deque[tuple[str, int, list[str]]] = deque((s, 0, []) for s in start)
    out: list[Step] = []
    while queue and len(out) < limit:
        nid, d, path = queue.popleft()
        if d >= depth:
            continue
        for _, nxt, hop in sorted(adj[nid]):
            if nxt in seen:
                continue
            seen.add(nxt)
            node = nodes[nxt]
            new_path = [*path, hop]
            if node["kind"] == "metric" and node["ref"] not in roots:
                notes = [node["note"]] if node["note"] else []
                out.append(Step(node["ref"], node["label"], d + 1, new_path, notes))
                if len(out) >= limit:
                    break
            queue.append((nxt, d + 1, new_path))
    return out
