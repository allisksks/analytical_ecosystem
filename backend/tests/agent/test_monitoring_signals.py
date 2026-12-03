"""Monitoring signals: norm, band, streak and cumulative deviation; a run over demo data."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from app.modules.agent import metric_map as mm
from app.modules.agent.offline import DuckDBData
from app.modules.monitoring.signals import Monitor, evaluate, last_full_week, maturity_days, summary

W0 = date(2026, 11, 23)  # a Monday


def weeks(values: list[float], end: date = W0) -> dict[date, float]:
    """Weekly series ending at `end` (the last value is the newest week)."""
    n = len(values)
    return {end - timedelta(days=7 * (n - 1 - i)): v for i, v in enumerate(values)}


def test_flat_series_is_ok() -> None:
    ev = evaluate(weeks([100, 101, 99, 100, 102, 98, 100, 101, 100]), W0)
    assert ev["status"] == "ok" and ev["weeks_outside"] == 0


def test_one_week_out_is_watch_two_is_red() -> None:
    base = [100, 101, 99, 100, 102, 98, 100, 101, 99, 100]
    assert evaluate(weeks([*base, 80]), W0)["status"] == "watch"
    ev = evaluate(weeks([*base, 85, 80]), W0)
    assert ev["status"] == "red" and ev["weeks_outside"] == 2
    assert ev["bad"] is True and ev["direction"] == "down"
    assert ev["cumulative"] < -30  # Σ(fact − norm) over the streak, not just the last week
    assert ev["since"] == (W0 - timedelta(days=7)).isoformat()


def test_slow_drift_is_caught_by_the_streak() -> None:
    # −1.5% a week: a single week looks like noise, the streak and the cumulative deviation do not
    drift = [100 * (1 - 0.015 * max(0, i - 8)) for i in range(16)]
    ev = evaluate(weeks(drift), W0)
    assert ev["status"] == "red" and ev["weeks_outside"] >= 2


def test_polarity_of_costs() -> None:
    base = [2.0, 2.1, 1.9, 2.0, 2.05, 1.95, 2.0, 2.0]
    assert evaluate(weeks([*base, 3.0, 3.1]), W0, higher_is_better=False)["bad"] is True
    assert evaluate(weeks([*base, 3.0, 3.1]), W0, higher_is_better=True)["bad"] is False


def test_short_history_is_no_data() -> None:
    assert evaluate(weeks([100, 90]), W0)["status"] == "no_data"


def test_weeks_and_maturity() -> None:
    assert last_full_week(date(2026, 12, 2)) == date(2026, 11, 23)
    assert maturity_days("retention_d7") == 7 and maturity_days("dau") == 0


async def test_run_on_demo_data(agent_data: Path) -> None:
    doc = mm.validate(mm.default_map())
    m = Monitor(DuckDBData(agent_data), doc)
    signals = await m.run()
    assert len(signals) >= 15
    s = summary(signals)
    assert sum(s.values()) == len(signals)
    by = {x.metric: x for x in signals}
    # a D7 metric never uses a week whose cohorts are younger than 7 days
    assert date.fromisoformat(by["retention_d7"].week) <= m.week - timedelta(days=7)
    assert by["dau"].layer == "outcome" and by["spend"].layer == "mechanic"
    assert by["spend"].bad is False  # spend is a budget decision, never «worsened»
    flagged = [x for x in signals if x.status in ("watch", "red")]
    assert all(x.chain for x in flagged if x.metric in {n["ref"] for n in doc["nodes"]})
    assert all(x.segments_consistent is not None for x in flagged if x.segments)
