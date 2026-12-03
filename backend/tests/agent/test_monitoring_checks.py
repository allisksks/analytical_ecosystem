"""Daily monitoring checks on demo data, with controlled breakages injected into the query results."""

from __future__ import annotations

import copy
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.agent.offline import DuckDBData
from app.modules.agent.ports import QueryResult
from app.modules.monitoring import checks as ch
from app.modules.monitoring.service import alerts_of, digest

TODAY = date.today()
YDAY = TODAY - timedelta(days=1)

Rewrite = Callable[[str, QueryResult], QueryResult]


class Tampered(DuckDBData):
    """Real demo data, with the result of chosen queries rewritten: a deterministic way to break one thing."""

    def __init__(self, data_dir: Path, rewrite: Rewrite) -> None:
        super().__init__(data_dir)
        self.rewrite = rewrite

    async def run(self, sql: str, *, limit: int = 5000, probe: bool = False) -> QueryResult:
        return self.rewrite(sql, await super().run(sql, limit=limit, probe=probe))


def cfg(**over: Any) -> dict[str, Any]:
    c = copy.deepcopy(ch.load_config())
    for path, v in over.items():
        node = c
        *head, last = path.split("__")
        for k in head:
            node = node[k]
        node[last] = v
    return c


def col(res: QueryResult, name: str) -> int:
    return res.columns.index(name)


def d(v: Any) -> date:
    return ch.to_date(v)


# ------------------------------------------------------------------ the judging rule
def test_judge_needs_threshold_and_spread() -> None:
    steady = [100.0, 101.0, 99.0, 100.0, 102.0, 98.0, 100.0]
    assert ch.judge(60.0, steady, 0.15, 0.30, 2)[0] == "red"
    assert ch.judge(80.0, steady, 0.15, 0.30, 2)[0] == "yellow"
    assert ch.judge(95.0, steady, 0.15, 0.30, 2)[0] is None  # inside the thresholds
    noisy = [100.0, 40.0, 160.0, 70.0, 130.0, 50.0, 150.0]
    assert ch.judge(60.0, noisy, 0.15, 0.30, 2)[0] is None  # a big deviation, but inside the usual spread


def test_config_is_complete() -> None:
    c = ch.load_config()
    assert set(ch.CHECK_IDS) <= set(c)
    assert c["ua_cohorts"]["yellow"] < c["ua_cohorts"]["red"]
    assert c["ua_cohorts"]["alert_growth"] is False


# ------------------------------------------------------------------ real data: contract of a result
async def test_all_checks_run_and_state_their_rules(monitor_data: Path) -> None:
    results = await ch.run_checks(DuckDBData(monitor_data))
    assert [r.id for r in results] == list(ch.CHECK_IDS)
    for r in results:
        assert r.rules and r.cadence and not r.error
        assert r.status in ("ok", "yellow", "red", "no_data")
        assert r.measured, f"{r.id}: silence must be credible — what was measured is reported"
    mm = results[2]
    assert any("очереди" in n for n in mm.notes)  # wait time / found share are stated as not measured


async def test_matchmaking_is_not_applicable_without_match_events(monitor_data: Path) -> None:
    def empty(sql: str, res: QueryResult) -> QueryResult:
        return QueryResult(res.columns, [], res.sql) if "match_start" in sql else res

    r = await ch.matchmaking(Tampered(monitor_data, empty), TODAY, ch.load_config())
    assert r.status == "no_data" and "Q-09" in r.notes[0]


# ------------------------------------------------------------------ injected breakages
async def test_lost_purchase_events_are_caught_with_a_hint(monitor_data: Path) -> None:
    def lose(sql: str, res: QueryResult) -> QueryResult:
        if "event_name = 'iap_purchase'" in sql:
            di, pi = col(res, "event_date"), col(res, "platform")
            res.rows = [[*r[:-1], 0.0 if d(r[di]) == YDAY and r[pi] == "ios" else r[-1]] for r in res.rows]
        return res

    r = await ch.data_flow(Tampered(monitor_data, lose), TODAY, cfg(data_flow__payments__min_missing_usd=1))
    f = next(x for x in r.findings if x.key == "flow:pay:ios:share")
    assert f.level in ("yellow", "red") and f.value == 0 and f.baseline and f.baseline > 0
    assert "Q-01" in f.detail or "версия" in f.detail
    assert not any(x.key == "flow:pay:android:share" for x in r.findings)


async def test_a_channel_that_stopped_is_red(monitor_data: Path) -> None:
    def drop(sql: str, res: QueryResult) -> QueryResult:
        if "FROM payments" in sql and "COUNT(*) AS n" in sql:
            di, pi = col(res, "event_date"), col(res, "platform")
            res.rows = [r for r in res.rows if not (d(r[di]) == YDAY and r[pi] == "android")]
        return res

    r = await ch.data_flow(Tampered(monitor_data, drop), TODAY, ch.load_config())
    f = next(x for x in r.findings if x.key == "flow:pay:android:silent")
    assert f.level == "red" and "провайдер" in f.detail


async def test_hour_holes_and_missing_service(monitor_data: Path) -> None:
    def tamper(sql: str, res: QueryResult) -> QueryResult:
        if "EXTRACT(HOUR FROM event_ts)" in sql and "FROM events" in sql:
            di, hi, ni = col(res, "event_date"), col(res, "h"), col(res, "n")
            res.rows = [
                [*r[:ni], 0.0, *r[ni + 1 :]] if d(r[di]) == YDAY and int(r[hi]) in (3, 4, 5, 6) else r for r in res.rows
            ]
        if "FROM ad_revenue" in sql:
            di = col(res, "d")
            res.rows = [r for r in res.rows if d(r[di]) != YDAY]
        return res

    r = await ch.data_flow(Tampered(monitor_data, tamper), TODAY, ch.load_config())
    hours = next(x for x in r.findings if x.key == "flow:hours:события")
    assert hours.level == "red" and hours.value == 4 and "03:00" in hours.title
    svc = next(x for x in r.findings if x.key == "flow:svc:ad_revenue")
    assert svc.level == "red" and "не пришли" in svc.detail


async def test_worse_cohort_is_caught_and_noise_is_not(monitor_data: Path) -> None:
    d1 = TODAY - timedelta(days=2)

    def worse(sql: str, res: QueryResult) -> QueryResult:
        if "FROM c" in sql and "LEFT JOIN ret" in sql:
            di, pi, si = col(res, "install_date"), col(res, "platform"), col(res, "source")
            r1 = col(res, "r1")
            rows = [list(r) for r in res.rows]
            for r in rows:
                if d(r[di]) == d1 and r[pi] == "ios" and r[si] != "organic":
                    r[r1] = 0.0  # nobody returned on day 1 in the whole paid iOS cohort
            # a retargeting campaign with a terrible cohort and a tiny paid campaign: neither is an alert
            rows.append([d1, "ios", "facebook_int", "facebook_int_retarget", 500, 0, 0, 0, 0, 0, 0, 100])
            rows.append([d1, "ios", "tiktokglobal_int", "tiny_test", 3, 0, 0, 0, 0, 0, 0, 5])
            res.rows = rows
        return res

    r = await ch.ua_cohorts(
        Tampered(monitor_data, worse), TODAY, cfg(ua_cohorts__min_events=3, ua_cohorts__min_installs__paid=10)
    )
    f = next(x for x in r.findings if x.key == "ua:ios:paid:весь закуп:r1")
    assert f.level == "red" and f.deviation is not None and f.deviation < -0.9 and f.day == d1.isoformat()
    assert not any("retarget" in x.segment or "tiny_test" in x.segment for x in r.findings)
    assert all((x.deviation or 0) < 0 for x in r.findings)  # only a cohort that is WORSE than usual is an alert
    assert r.notes and "Маленьких" in r.notes[-1]


async def test_empty_region_is_caught_in_both_queues(monitor_data: Path) -> None:
    def empty_eu(sql: str, res: QueryResult) -> QueryResult:
        if "match_start" in sql:
            di, ci = col(res, "d"), col(res, "country")
            idx = [col(res, n) for n in ("players", "newbies")]
            for r in res.rows:
                if d(r[di]) == YDAY and r[ci] in ("DE", "GB", "FR", "RU", "TR"):
                    for i in idx:
                        r[i] = round(num(r[i]) * 0.3)
        return res

    def num(v: Any) -> float:
        return float(v)

    r = await ch.matchmaking(Tampered(monitor_data, empty_eu), TODAY, ch.load_config())
    keys = {x.key: x for x in r.findings}
    assert keys["mm:EU:все очереди:players"].level == "red"
    assert keys["mm:EU:очередь новичков:players"].deviation is not None
    assert not any(k.startswith("mm:NA:") for k in keys)


# ------------------------------------------------------------------ silence and "news"
def test_daily_digest_is_silent_when_nothing_is_new() -> None:
    old_yellow = {"key": "a", "level": "yellow", "new": False, "title": "x"}
    red = {"key": "b", "level": "red", "new": False, "title": "y"}
    run = SimpleNamespace(
        week=date(2026, 11, 23),
        summary={},
        signals=[],
        checks=[{"id": "ua_cohorts", "title": "UA", "status": "yellow", "findings": [old_yellow]}],
    )
    assert digest(run, "", "daily")["silent"] is True  # a yellow that is still going is not repeated every morning
    run.checks[0]["findings"] = [old_yellow, red, {**old_yellow, "key": "c", "new": True}]
    out = digest(run, "https://x", "daily")
    assert out["silent"] is False and [a["key"] for a in alerts_of(run.checks)] == [
        "b",
        "c",
    ]  # red first, new yellow after
    assert digest(run, "", "weekly")["silent"] is False


def test_finding_keys_recognise_a_problem_in_the_next_run() -> None:
    prev = [{"findings": [{"key": "flow:pay:ios:share"}]}, {"findings": []}]
    assert ch.finding_keys(prev) == {"flow:pay:ios:share"}


@pytest.mark.parametrize("cid", ch.CHECK_IDS)
def test_each_check_has_thresholds_in_the_yaml(cid: str) -> None:
    assert ch.load_config()[cid]["cadence"]
