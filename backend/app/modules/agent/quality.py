"""Quality of the agent's own work: metrics, failures and what needs a human, computed from the journal.

The dashboard "Качество агента" reads this module. Every number comes from one source, the table ``agent_runs``
(one row per question), so the dashboard and the journal cannot disagree: a failure listed here is a run in the
journal, opened by its id. Targets and definitions live in ``starter_kit/agent/quality_metrics.yaml``.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import yaml

from app.modules.agent.knowledge import KIT_DIR

CONFIG_PATH = KIT_DIR / "agent" / "quality_metrics.yaml"
TRUSTED_LEVELS = ("template", "semantic", "decomposition", "ready")
SEED_PREFIX = "seed-"


@lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    return dict(yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")))


@dataclass
class Run:
    """The columns of agent_runs the dashboard needs (plain data: the module is testable without a database)."""

    id: str
    at: datetime
    conversation_id: str
    channel: str
    question: str
    outcome: str
    level: str
    elapsed_ms: float
    rules: list[str]
    reason: str
    degraded: bool
    rating: int
    kb_item_id: str | None
    escalation_status: str
    trace: list[dict[str, Any]] = field(default_factory=list)


def from_row(r: Any) -> Run:
    reply = r.reply or {}
    return Run(
        id=str(r.id),
        at=r.created_at,
        conversation_id=r.conversation_id,
        channel=r.channel,
        question=r.question,
        outcome=r.outcome,
        level=r.level or "",
        elapsed_ms=float(r.elapsed_ms or 0),
        rules=list(r.rules or []),
        reason=r.reason or "",
        degraded=bool(r.degraded),
        rating=int(r.rating or 0),
        kb_item_id=str(r.kb_item_id) if r.kb_item_id else None,
        escalation_status=r.escalation_status or "",
        trace=list(reply.get("trace") or []),
    )


# ---- failures -------------------------------------------------------------------------------------------------------
def failed_step(run: Run, technical: set[str]) -> dict[str, Any] | None:
    """The first technical step that failed. A failed rule check (SRM, scale) is a methodological stop, not a failure."""
    for st in run.trace:
        if st.get("status") == "fail" and st.get("skill") in technical:
            return st
    return None


def signature(step: dict[str, Any]) -> str:
    """Same stage and cause without numbers and identifiers: how repeated failures are grouped."""
    cause = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d+(?:[.,]\d+)?", "N", str(step.get("detail", "")))
    return f"{step.get('skill')}: {cause.strip()[:90]}"


# ---- numbers --------------------------------------------------------------------------------------------------------
def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def share(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def raw_values(runs: list[Run], technical: set[str]) -> tuple[dict[str, float | None], dict[str, int]]:
    """Values of all metrics and the sizes of the samples they stand on."""
    total = len(runs)
    answers = [r for r in runs if r.outcome == "answer"]
    done = [r for r in runs if r.outcome in ("answer", "refuse", "escalate")]
    rated = [r for r in runs if r.rating]
    p90 = percentile([r.elapsed_ms / 1000 for r in answers], 0.9)
    values: dict[str, float | None] = {
        "time_p90": round(p90, 2) if p90 is not None else None,
        "autonomy": share(sum(r.outcome in ("answer", "refuse") for r in done), len(done)),
        "failure_rate": share(sum(failed_step(r, technical) is not None for r in runs), total),
        "satisfaction": share(sum(r.rating > 0 for r in rated), len(rated)),
        "kb_share": share(sum(bool(r.kb_item_id) for r in answers), len(answers)),
        "trusted_level": share(sum(r.level in TRUSTED_LEVELS for r in answers), len(answers)),
        "clarify_rate": share(sum(r.outcome == "clarify" for r in runs), total),
        "degraded_share": share(sum(r.degraded for r in runs), total),
    }
    sizes = {
        "time_p90": len(answers),
        "autonomy": len(done),
        "failure_rate": total,
        "satisfaction": len(rated),
        "kb_share": len(answers),
        "trusted_level": len(answers),
        "clarify_rate": total,
        "degraded_share": total,
    }
    return values, sizes


def verdict(spec: dict[str, Any], value: float | None, n: int, min_runs: int) -> str:
    """ok / warn / bad against the target; "nodata" when there is nothing to judge, "low" for a small sample."""
    if value is None or n == 0:
        return "nodata"
    if n < min_runs:
        return "low"
    lower = spec["direction"] == "lower"
    if (value <= spec["target"]) if lower else (value >= spec["target"]):
        return "ok"
    if (value <= spec["warn"]) if lower else (value >= spec["warn"]):
        return "warn"
    return "bad"


def split(runs: list[Run], now: datetime, days: int, ignore: set[str]) -> tuple[list[Run], list[Run]]:
    start, prev_start = now - timedelta(days=days), now - timedelta(days=2 * days)
    usable = [r for r in runs if r.channel not in ignore]
    return (
        [r for r in usable if r.at >= start],
        [r for r in usable if prev_start <= r.at < start],
    )


def build(runs: list[Run], now: datetime | None = None, days: int | None = None) -> dict[str, Any]:
    """The whole dashboard payload for one project."""
    cfg = load_config()
    now = now or datetime.now(UTC)
    days = days or int(cfg["window_days"])
    technical = set(cfg["technical_stages"])
    cur, prev = split(runs, now, days, set(cfg["ignore_channels"]))
    cur_vals, cur_n = raw_values(cur, technical)
    prev_vals, _ = raw_values(prev, technical)

    metrics = []
    for spec in cfg["metrics"]:
        k = spec["key"]
        v, p = cur_vals[k], prev_vals[k]
        improved = None
        if v is not None and p is not None and v != p:
            improved = (v < p) if spec["direction"] == "lower" else (v > p)
        metrics.append(
            {
                **spec,
                "value": v,
                "previous": p,
                "delta": round(v - p, 4) if v is not None and p is not None else None,
                "improved": improved,
                "n": cur_n[k],
                "status": verdict(spec, v, cur_n[k], int(cfg["min_runs"])),
            }
        )

    # failures: every one is a journal run, opened by its id
    failures = []
    sigs: Counter[str] = Counter()
    first_seen: dict[str, str] = {}
    for r in sorted(cur, key=lambda x: x.at):
        st = failed_step(r, technical)
        if not st:
            continue
        sg = signature(st)
        sigs[sg] += 1
        first_seen.setdefault(sg, r.at.isoformat())
        failures.append(
            {
                "run_id": r.id,
                "at": r.at.isoformat(),
                "question": r.question[:160],
                "stage": st.get("skill"),
                "stage_name": st.get("name"),
                "cause": str(st.get("detail", ""))[:200],
                "outcome": r.outcome,
                "needs_human": r.outcome == "escalate" and r.escalation_status in ("open", "taken"),
            }
        )
    failures.reverse()  # newest first
    by_stage = Counter(f"{f['stage']} {f['stage_name']}" for f in failures)
    recurring = [{"signature": s, "count": n, "since": first_seen[s]} for s, n in sigs.most_common() if n >= 2][:10]

    # what needs a human: open escalations by age
    stale = float(cfg["escalation"]["stale_hours"])
    queue = []
    for r in sorted((x for x in runs if x.escalation_status in ("open", "taken")), key=lambda x: x.at):
        age = (now - r.at).total_seconds() / 3600
        queue.append(
            {
                "run_id": r.id,
                "question": r.question[:160],
                "reason": r.reason.split(":")[0][:120],
                "status": r.escalation_status,
                "age_hours": round(age, 1),
                "overdue": age > stale,
            }
        )

    # daily series for the charts
    series = []
    for i in range(days - 1, -1, -1):
        d0 = (now - timedelta(days=i)).replace(hour=0, minute=0, second=0, microsecond=0)
        d1 = d0 + timedelta(days=1)
        day = [r for r in cur if d0 <= r.at < d1]
        ans = [r.elapsed_ms / 1000 for r in day if r.outcome == "answer"]
        p90 = percentile(ans, 0.9)
        series.append(
            {
                "date": d0.date().isoformat(),
                "total": len(day),
                "answer": sum(r.outcome == "answer" for r in day),
                "clarify": sum(r.outcome == "clarify" for r in day),
                "escalate": sum(r.outcome == "escalate" for r in day),
                "refuse": sum(r.outcome == "refuse" for r in day),
                "failed": sum(failed_step(r, technical) is not None for r in day),
                "p90": round(p90, 2) if p90 is not None else None,
            }
        )

    outcomes = Counter(r.outcome for r in cur)
    last = max((r.at for r in runs if r.channel not in cfg["ignore_channels"]), default=None)
    return {
        "window": {
            "days": days,
            "from": (now - timedelta(days=days)).isoformat(),
            "to": now.isoformat(),
            "previous_from": (now - timedelta(days=2 * days)).isoformat(),
        },
        "freshness": {
            "last_run_at": last.isoformat() if last else None,
            "hours_since_last_run": round((now - last).total_seconds() / 3600, 1) if last else None,
            "source": "журнал агента (agent_runs)",
            "demo_runs": sum(r.conversation_id.startswith(SEED_PREFIX) for r in cur),
        },
        "total": len(cur),
        "previous_total": len(prev),
        "outcomes": {k: outcomes.get(k, 0) for k in ("answer", "clarify", "escalate", "refuse")},
        "levels": dict(Counter(r.level for r in cur if r.outcome == "answer" and r.level)),
        "metrics": metrics,
        "series": series,
        "failures": failures[:30],
        "failure_total": len(failures),
        "failures_by_stage": [{"stage": k, "count": n} for k, n in by_stage.most_common()],
        "recurring_failures": recurring,
        "needs_human": {
            "open_escalations": len(queue),
            "overdue": sum(q["overdue"] for q in queue),
            "failures_waiting": sum(f["needs_human"] for f in failures),
            "items": queue[:15],
        },
        "top_rules": Counter(c for r in cur for c in r.rules).most_common(8),
        "top_reasons": Counter(
            r.reason.split(":")[0][:80] for r in cur if r.outcome in ("escalate", "refuse")
        ).most_common(8),
        # the dashboard and the journal agree: both are counted from the same rows
        "consistency": {"journal_runs": len(cur), "sum_of_outcomes": sum(outcomes.values())},
    }
