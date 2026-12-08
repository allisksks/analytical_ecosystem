"""Dashboard of the agent's own work: numbers come from the journal, failures are found by stage."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.modules.agent import quality
from app.modules.agent.quality import Run

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
TECH = {"B4", "B5", "B6", "B7", "C1"}


def run(i: int, hours_ago: float = 1, outcome: str = "answer", **kw) -> Run:
    base = {
        "id": f"run-{i}",
        "at": NOW - timedelta(hours=hours_ago),
        "conversation_id": f"conv-{i}",
        "channel": "web",
        "question": f"вопрос {i}",
        "outcome": outcome,
        "level": "template" if outcome == "answer" else "",
        "elapsed_ms": 2000,
        "rules": [],
        "reason": "",
        "degraded": False,
        "rating": 0,
        "kb_item_id": "kb" if outcome == "answer" else None,
        "escalation_status": "open" if outcome == "escalate" else "",
        "trace": [],
    }
    base.update(kw)
    return Run(**base)


def failing(stage: str, detail: str, i: int, **kw) -> Run:
    return run(
        i,
        outcome="escalate",
        reason=f"расчёт упал на источнике: {detail}",
        trace=[{"skill": stage, "name": "этап", "status": "fail", "detail": detail}],
        **kw,
    )


def metric(d: dict, key: str) -> dict:
    return next(m for m in d["metrics"] if m["key"] == key)


def test_at_least_five_metrics_with_definition_and_target():
    d = quality.build([run(i) for i in range(12)], NOW)
    assert len(d["metrics"]) >= 5
    for m in d["metrics"]:
        assert m["measures"] and m["why"] and m["formula"] and m["source"] and m["better"]
        assert m["target"] is not None and m["unit"] in ("s", "pct")


def test_values_and_verdict_against_target():
    runs = [run(i, elapsed_ms=2000, rating=1) for i in range(9)] + [run(9, elapsed_ms=2000, rating=-1)]
    d = quality.build(runs, NOW)
    assert metric(d, "satisfaction")["value"] == 0.9 and metric(d, "satisfaction")["status"] == "ok"
    assert metric(d, "time_p90")["value"] == 2.0 and metric(d, "time_p90")["status"] == "ok"
    assert metric(d, "kb_share")["value"] == 1.0


def test_small_sample_is_not_judged():
    d = quality.build([run(i) for i in range(3)], NOW)
    assert metric(d, "kb_share")["status"] == "low"
    empty = quality.build([], NOW)
    assert metric(empty, "kb_share")["status"] == "nodata" and empty["total"] == 0


def test_failure_is_a_technical_stage_only():
    srm = run(1, outcome="escalate", trace=[{"skill": "C4", "name": "SRM", "status": "fail", "detail": "SRM p=0.001"}])
    boom = failing("C1", "таймаут источника 30 c", 2)
    d = quality.build([srm, boom, *[run(i) for i in range(10, 18)]], NOW)
    assert d["failure_total"] == 1  # the SRM stop is a methodological decision, not a failure
    f = d["failures"][0]
    assert f["stage"] == "C1" and f["run_id"] == "run-2" and f["needs_human"] is True
    assert metric(d, "failure_rate")["value"] == round(1 / 10, 4)


def test_repeated_failures_are_grouped_without_numbers():
    runs = [failing("C1", f"таймаут источника {20 + i} c", i, at=NOW - timedelta(hours=i + 1)) for i in range(3)]
    runs.append(failing("B7", "после 2 исправлений: колонка не найдена", 9))
    d = quality.build(runs, NOW)
    assert d["recurring_failures"][0]["count"] == 3 and d["recurring_failures"][0]["signature"].startswith("C1")
    assert {s["stage"].split()[0] for s in d["failures_by_stage"]} == {"C1", "B7"}


def test_previous_period_gives_the_trend():
    cur = [run(i, outcome="clarify") for i in range(5)] + [run(i + 5) for i in range(5)]
    old = [run(100 + i, hours_ago=24 * 35, outcome="clarify") for i in range(8)] + [run(200, hours_ago=24 * 35)] * 2
    d = quality.build(cur + old, NOW)
    m = metric(d, "clarify_rate")
    assert m["value"] == 0.5 and m["previous"] == 0.8 and m["improved"] is True  # lower is better


def test_exam_channel_is_not_user_work():
    d = quality.build([run(i, channel="exam") for i in range(20)] + [run(99)], NOW)
    assert d["total"] == 1


def test_queue_marks_overdue_escalations():
    old = run(1, hours_ago=30, outcome="escalate")
    fresh = run(2, hours_ago=2, outcome="escalate")
    d = quality.build([old, fresh], NOW)
    assert d["needs_human"]["open_escalations"] == 2 and d["needs_human"]["overdue"] == 1
    assert d["needs_human"]["items"][0]["run_id"] == "run-1"  # the oldest first


def test_dashboard_agrees_with_the_journal():
    runs = [run(i) for i in range(6)] + [run(10 + i, outcome="clarify") for i in range(3)] + [failing("C1", "x", 20)]
    d = quality.build(runs, NOW)
    assert d["consistency"] == {"journal_runs": 10, "sum_of_outcomes": 10}
    assert sum(day["total"] for day in d["series"]) == 10
    assert len(d["series"]) == 30


def test_demo_runs_are_counted_and_labelled():
    seed = run(1, conversation_id="seed-abc")
    d = quality.build([seed, run(2)], NOW)
    assert d["freshness"]["demo_runs"] == 1 and d["freshness"]["last_run_at"]
