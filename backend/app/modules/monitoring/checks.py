"""Daily monitoring checks: UA cohorts, payment services and data flow, living matchmaking.

One contract for all of them (thresholds live in ``starter_kit/agent/monitoring_checks.yaml``):
* the newest *mature* point of a segment is compared with the median of the previous N points of the same segment;
* an alert needs the deviation to pass the threshold (yellow / red) AND the value to be outside the usual spread
  (median ± k robust sigmas): a naturally noisy metric is not an alert;
* small samples are not judged (noise), and the check says how many were skipped;
* when everything is within the norm the check is silent: the result is ``ok`` with no findings;
* what the check could not measure is stated (``notes``), never silently dropped.

Checks read data through the agent's data port (the same query guard, row rules and masking as a person), so they
run identically on the platform and on offline demo files.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from statistics import median
from typing import Any

import yaml

from app.modules.agent.knowledge import KIT_DIR
from app.modules.agent.ports import QueryFailed, QueryRejected

CONFIG_PATH = KIT_DIR / "agent" / "monitoring_checks.yaml"
CHECK_IDS = ("ua_cohorts", "data_flow", "matchmaking")
LEVEL_RANK = {"red": 2, "yellow": 1}


@lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    return dict(yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")))


@dataclass
class Finding:
    check: str
    key: str  # stable id of the problem: the next runs recognise it (new / still going)
    level: str  # yellow | red
    title: str
    segment: str = ""
    metric: str = ""
    day: str | None = None
    value: float | None = None
    baseline: float | None = None
    deviation: float | None = None
    detail: str = ""
    new: bool = True


@dataclass
class CheckResult:
    id: str
    title: str
    cadence: str
    rules: list[str]
    status: str = "ok"  # ok | yellow | red | no_data
    findings: list[Finding] = field(default_factory=list)
    measured: list[dict[str, Any]] = field(default_factory=list)  # what was looked at, so silence is credible
    notes: list[str] = field(default_factory=list)
    error: str = ""

    def finish(self) -> CheckResult:
        self.findings.sort(key=lambda f: (-LEVEL_RANK[f.level], -abs(f.deviation or 0)))
        if self.error:
            self.status = "no_data"
        elif any(f.level == "red" for f in self.findings):
            self.status = "red"
        elif self.findings:
            self.status = "yellow"
        return self

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


# ------------------------------------------------------------------ small helpers
def to_date(v: Any) -> date:
    return v if isinstance(v, date) and not hasattr(v, "hour") else date.fromisoformat(str(v)[:10])


def num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def judge(
    value: float, base: list[float], yellow: float, red: float, sigmas: float
) -> tuple[str | None, float | None, float]:
    """(level, relative deviation, median). Level only when the deviation passes the threshold and the value is
    outside the usual spread (median ± sigmas · 1.4826 · MAD; a flat history has no spread to hide in)."""
    med = median(base)
    if med == 0:
        return None, None, med
    dev = (value - med) / abs(med)
    mad = median(abs(x - med) for x in base)
    outside = mad == 0 or abs(value - med) > sigmas * 1.4826 * mad
    if not outside:
        return None, dev, med
    if abs(dev) >= red:
        return "red", dev, med
    if abs(dev) >= yellow:
        return "yellow", dev, med
    return None, dev, med


def pct(v: float | None) -> str:
    return "—" if v is None else f"{v * 100:+.0f}%"


# ------------------------------------------------------------------ 1. UA cohorts
UA_SQL = """
WITH c AS (
    SELECT user_id, install_date, platform, source, campaign, COALESCE(cpi_usd, 0) AS cpi
    FROM users
    WHERE install_date >= CURRENT_DATE - INTERVAL '{lookback} day' AND install_date <= CURRENT_DATE - INTERVAL '1 day'
), ret AS (
    SELECT m.user_id, MAX(CASE WHEN m.day_n = 1 THEN 1 ELSE 0 END) AS r1, MAX(CASE WHEN m.day_n = 7 THEN 1 ELSE 0 END) AS r7
    FROM mart_retention m JOIN c ON c.user_id = m.user_id
    WHERE m.day_n IN (1, 7)
    GROUP BY m.user_id
), pay AS (
    SELECT p.user_id
         , SUM(CASE WHEN p.event_date <= c.install_date + INTERVAL '1 day' THEN p.revenue_usd ELSE 0 END) AS iap1
         , SUM(CASE WHEN p.event_date <= c.install_date + INTERVAL '7 day' THEN p.revenue_usd ELSE 0 END) AS iap7
    FROM payments p JOIN c ON c.user_id = p.user_id
    WHERE p.event_date >= c.install_date
    GROUP BY p.user_id
), ads AS (
    SELECT a.user_id
         , SUM(CASE WHEN a.event_date <= c.install_date + INTERVAL '1 day' THEN a.revenue_usd ELSE 0 END) AS ad1
         , SUM(CASE WHEN a.event_date <= c.install_date + INTERVAL '7 day' THEN a.revenue_usd ELSE 0 END) AS ad7
    FROM ad_revenue a JOIN c ON c.user_id = a.user_id
    WHERE a.event_date >= c.install_date
    GROUP BY a.user_id
)
SELECT c.install_date, c.platform, c.source, c.campaign
     , COUNT(*) AS installs
     , SUM(COALESCE(ret.r1, 0)) AS r1
     , SUM(COALESCE(ret.r7, 0)) AS r7
     , SUM(CASE WHEN COALESCE(pay.iap1, 0) > 0 THEN 1 ELSE 0 END) AS payers1
     , SUM(CASE WHEN COALESCE(pay.iap7, 0) > 0 THEN 1 ELSE 0 END) AS payers7
     , SUM(COALESCE(pay.iap1, 0) + COALESCE(ads.ad1, 0)) AS rev1
     , SUM(COALESCE(pay.iap7, 0) + COALESCE(ads.ad7, 0)) AS rev7
     , SUM(c.cpi) AS spend
FROM c
LEFT JOIN ret ON ret.user_id = c.user_id
LEFT JOIN pay ON pay.user_id = c.user_id
LEFT JOIN ads ON ads.user_id = c.user_id
GROUP BY c.install_date, c.platform, c.source, c.campaign
"""

METRIC_LABELS = {
    "installs": "инсталлы органики",
    "r1": "R1",
    "r7": "R7",
    "conv_d1": "конверсия в платящего D1",
    "conv_d7": "конверсия в платящего D7",
    "ltv_d1": "LTV D1",
    "ltv_d7": "LTV D7",
    "roas_d1": "ROAS D1",
    "roas_d7": "ROAS D7",
}
LEVEL_LABELS = {"organic": "органика", "paid": "весь закуп", "source": "источник", "campaign": "кампания"}
SUM_FIELDS = ("installs", "r1", "r7", "payers1", "payers7", "rev1", "rev7", "spend")
# events behind a metric: a rate or an average built on a handful of events is noise
SUPPORT = {
    "r1": "r1",
    "r7": "r7",
    "conv_d1": "payers1",
    "conv_d7": "payers7",
    "ltv_d1": "payers1",
    "ltv_d7": "payers7",
    "roas_d1": "payers1",
    "roas_d7": "payers7",
    "installs": "installs",
}


def _cohort_metrics(a: dict[str, float]) -> dict[str, float | None]:
    n = a["installs"]
    if n <= 0:
        return {}
    spend = a["spend"]
    return {
        "installs": n,
        "r1": a["r1"] / n,
        "r7": a["r7"] / n,
        "conv_d1": a["payers1"] / n,
        "conv_d7": a["payers7"] / n,
        "ltv_d1": a["rev1"] / n,
        "ltv_d7": a["rev7"] / n,
        "roas_d1": a["rev1"] / spend if spend > 0 else None,
        "roas_d7": a["rev7"] / spend if spend > 0 else None,
        **{f"n_{m}": a[f] for m, f in SUPPORT.items()},
    }


async def ua_cohorts(data: Any, today: date, cfg: dict[str, Any]) -> CheckResult:
    c = cfg["ua_cohorts"]
    res = CheckResult(
        "ua_cohorts",
        c["title"],
        c["cadence"],
        rules=[
            f"Только UA-инсталлы: ретаргетинг не смотрим; платформы {', '.join(c['platforms'])} отдельно, три уровня — органика и весь закуп, источники, кампании.",
            "D1-метрики (R1, конверсия, LTV, ROAS) — по когорте позавчерашнего дня, D7 — по когорте недельной давности: только созревшие.",
            f"База — медиана {c['baseline_cohorts']} предыдущих когорт того же сегмента. Отклонение {c['yellow'] * 100:.0f}%+ — жёлтый, {c['red'] * 100:.0f}%+ — красный, и значение вне обычного разброса.",
            "Рост LTV и ROAS у источников и кампаний не алертим: обычно это один кит в маленькой когорте. Маленькие когорты не смотрим. Выручка net: покупки + реклама.",
            "Если всё в норме — молчим.",
        ],
    )
    lookback = 8 + int(c["baseline_cohorts"]) + 2
    try:
        out = await data.run(UA_SQL.format(lookback=lookback), limit=20000)
    except (QueryFailed, QueryRejected) as exc:
        res.error = str(exc)[:300]
        return res.finish()
    cols = {n: i for i, n in enumerate(out.columns)}
    acc: dict[tuple[str, str, str], dict[date, dict[str, float]]] = defaultdict(
        lambda: defaultdict(lambda: dict.fromkeys(SUM_FIELDS, 0.0))
    )
    retarget = str(c["retargeting_campaign"]).lower()
    for row in out.rows:
        platform = str(row[cols["platform"]])
        if platform not in c["platforms"]:
            continue
        day, source, campaign = (
            to_date(row[cols["install_date"]]),
            str(row[cols["source"]]),
            str(row[cols["campaign"]] or ""),
        )
        if retarget and retarget in campaign.lower():
            continue
        keys = (
            [("organic", platform, "organic")]
            if source == "organic"
            else [
                ("paid", platform, "весь закуп"),
                ("source", platform, source),
                ("campaign", platform, campaign or source),
            ]
        )
        for key in keys:
            bucket = acc[key][day]
            for f in SUM_FIELDS:
                bucket[f] += num(row[cols[f]])
    d1, d7, d0 = today - timedelta(days=2), today - timedelta(days=8), today - timedelta(days=1)
    stats: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: {"checked": 0, "small": 0, "flagged": 0})
    for (level, platform, seg), by_day in sorted(acc.items()):
        min_n = int(c["min_installs"][level])
        series = {d: _cohort_metrics(v) for d, v in by_day.items()}
        evaluated = [(d1, c["d1_metrics"]), (d7, c["d7_metrics"])]
        if level == "organic":
            evaluated.append((d0, ["installs"]))
        for day, metrics in evaluated:
            now = series.get(day)
            st = stats[(level, platform)]
            if not now or (now["installs"] or 0) < min_n:
                st["small"] += 1
                continue
            st["checked"] += 1
            prev_days = [day - timedelta(days=k) for k in range(1, int(c["baseline_cohorts"]) + 1)]
            for metric in metrics:
                v = now.get(metric)
                if v is None:
                    continue
                base = [
                    x
                    for d in prev_days
                    if (s := series.get(d)) and (s["installs"] or 0) >= min_n and (x := s.get(metric)) is not None
                ]
                if len(base) < int(c["min_baseline_days"]):
                    continue
                support = [x for d in prev_days if (s := series.get(d)) and (x := s.get(f"n_{metric}")) is not None]
                if metric != "installs" and median(support or [0]) < c["min_events"]:
                    continue
                level_, dev, med = judge(v, base, c["yellow"], c["red"], c["spread_sigmas"])
                if level_ is None or dev is None:
                    continue
                if dev > 0 and not c["alert_growth"]:
                    continue
                if dev > 0 and level in c["ignore_growth"]["levels"] and metric in c["ignore_growth"]["metrics"]:
                    continue
                stats[(level, platform)]["flagged"] += 1
                where = f"{platform} · {LEVEL_LABELS[level]}" + (f" «{seg}»" if level in ("source", "campaign") else "")
                res.findings.append(
                    Finding(
                        "ua_cohorts",
                        f"ua:{platform}:{level}:{seg}:{metric}",
                        level_,
                        f"{where}: {METRIC_LABELS[metric]} {pct(dev)} к медиане",
                        segment=where,
                        metric=metric,
                        day=day.isoformat(),
                        value=v,
                        baseline=med,
                        deviation=dev,
                        detail=f"когорта {day.isoformat()}, {int(now['installs'] or 0)} инсталлов; медиана {len(base)} прошлых когорт",
                    )
                )
    res.measured = [{"platform": p, "level": LEVEL_LABELS[lv], **s} for (lv, p), s in sorted(stats.items())]
    skipped = sum(s["small"] for s in stats.values())
    if skipped:
        res.notes.append(f"Маленьких когорт пропущено: {skipped} (шум; пороги размера — в monitoring_checks.yaml).")
    del res.findings[int(c["max_findings"]) :]
    return res.finish()


# ------------------------------------------------------------------ 2. payment services and data flow
PAY_SQL = """
SELECT event_date, platform, app_version, COUNT(*) AS n, SUM(revenue_usd) AS usd
FROM payments
WHERE event_date >= CURRENT_DATE - INTERVAL '{days} day' AND event_date <= CURRENT_DATE - INTERVAL '1 day'
GROUP BY event_date, platform, app_version
"""
EVENT_PAY_SQL = """
SELECT event_date, platform, app_version, COUNT(*) AS n
FROM events
WHERE event_name = 'iap_purchase'
  AND event_date >= CURRENT_DATE - INTERVAL '{days} day' AND event_date <= CURRENT_DATE - INTERVAL '1 day'
GROUP BY event_date, platform, app_version
"""
HOUR_EVENTS_SQL = """
SELECT event_date, EXTRACT(HOUR FROM event_ts) AS h, COUNT(*) AS n
FROM events
WHERE event_date >= CURRENT_DATE - INTERVAL '{days} day' AND event_date <= CURRENT_DATE - INTERVAL '1 day'
GROUP BY event_date, EXTRACT(HOUR FROM event_ts)
"""
HOUR_INSTALLS_SQL = """
SELECT install_date AS event_date, EXTRACT(HOUR FROM install_ts) AS h, COUNT(*) AS n
FROM users
WHERE install_date >= CURRENT_DATE - INTERVAL '{days} day' AND install_date <= CURRENT_DATE - INTERVAL '1 day'
GROUP BY install_date, EXTRACT(HOUR FROM install_ts)
"""
SERVICES_SQL = {
    "spend": (
        "Расходы на закупку",
        "SELECT install_date AS d, SUM(spend_usd) AS v FROM mart_ua WHERE install_date >= CURRENT_DATE - INTERVAL '{days} day' AND install_date <= CURRENT_DATE - INTERVAL '1 day' GROUP BY install_date",
    ),
    "ad_revenue": (
        "Рекламная выручка",
        "SELECT event_date AS d, SUM(revenue_usd) AS v FROM ad_revenue WHERE event_date >= CURRENT_DATE - INTERVAL '{days} day' AND event_date <= CURRENT_DATE - INTERVAL '1 day' GROUP BY event_date",
    ),
    "cohort_report": (
        "Отчёт по когортам (инсталлы)",
        "SELECT install_date AS d, COUNT(*) AS v FROM users WHERE install_date >= CURRENT_DATE - INTERVAL '{days} day' AND install_date <= CURRENT_DATE - INTERVAL '1 day' GROUP BY install_date",
    ),
}


def _daily(rows: list[list[Any]], cols: list[str], value: str) -> dict[date, float]:
    di, vi = cols.index("d"), cols.index(value)
    return {to_date(r[di]): num(r[vi]) for r in rows}


async def data_flow(data: Any, today: date, cfg: dict[str, Any]) -> CheckResult:
    c = cfg["data_flow"]
    pc, hc, sc = c["payments"], c["hours"], c["services"]
    days = int(c["baseline_days"]) + 2
    yday = today - timedelta(days=1)
    prev = [yday - timedelta(days=k) for k in range(1, int(c["baseline_days"]) + 1)]
    res = CheckResult(
        "data_flow",
        c["title"],
        c["cadence"],
        rules=[
            "Платежи: по каждому каналу (магазину) сравниваем факт стора с тем, сколько платежей увидела аналитика (событие покупки).",
            f"Алерт — доля ушла от нормы за {c['baseline_days']} дней на {pc['share_drop_pp']}+ п.п. и недобор за день от ${pc['min_missing_usd']}, либо в канале пропали платежи или провайдер перестал выгружать. В алерте — подсказка, кто врёт.",
            f"Поток по часам: события и инсталлы; час-дыра — меньше {hc['hole_ratio'] * 100:.0f}% обычного объёма для этого часа.",
            "Сервисы за день: расходы, рекламная выручка, отчёт по когортам — данные пришли и не просели.",
            "Сколько платят игроки, не алертим: это перформанс продукта, а не техника. Если всё сходится — молчим.",
        ],
    )
    try:
        pay = await data.run(PAY_SQL.format(days=days), limit=20000)
        evt = await data.run(EVENT_PAY_SQL.format(days=days), limit=20000)
        h_events = await data.run(HOUR_EVENTS_SQL.format(days=days), limit=20000)
        h_installs = await data.run(HOUR_INSTALLS_SQL.format(days=days), limit=20000)
        services = {k: await data.run(sql.format(days=days), limit=5000) for k, (_t, sql) in SERVICES_SQL.items()}
    except (QueryFailed, QueryRejected) as exc:
        res.error = str(exc)[:300]
        return res.finish()

    # ---- payments by channel: fact of the store vs what analytics saw
    pi = {n: i for i, n in enumerate(pay.columns)}
    ei = {n: i for i, n in enumerate(evt.columns)}
    fact: dict[tuple[date, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
    fact_v: dict[tuple[date, str, str], tuple[float, float]] = {}
    for r in pay.rows:
        d, pf, ver = to_date(r[pi["event_date"]]), str(r[pi["platform"]]), str(r[pi["app_version"]])
        fact[(d, pf)][0] += num(r[pi["n"]])
        fact[(d, pf)][1] += num(r[pi["usd"]])
        fact_v[(d, pf, ver)] = (num(r[pi["n"]]), num(r[pi["usd"]]))
    seen: dict[tuple[date, str], float] = defaultdict(float)
    seen_v: dict[tuple[date, str, str], float] = {}
    for r in evt.rows:
        d, pf, ver = to_date(r[ei["event_date"]]), str(r[ei["platform"]]), str(r[ei["app_version"]])
        seen[(d, pf)] += num(r[ei["n"]])
        seen_v[(d, pf, ver)] = num(r[ei["n"]])
    for pf in sorted({k[1] for k in fact}):
        n_y, usd_y = fact.get((yday, pf), [0.0, 0.0])
        base_n = [fact[(d, pf)][0] for d in prev if (d, pf) in fact]
        shares = [
            min(seen.get((d, pf), 0.0) / fact[(d, pf)][0], 1.5)
            for d in prev
            if (d, pf) in fact and fact[(d, pf)][0] >= pc["min_payments_per_day"]
        ]
        res.measured.append({"stream": f"платежи · {pf}", "fact": n_y, "norm": median(base_n) if base_n else None})
        if base_n and median(base_n) >= pc["min_payments_per_day"] and n_y == 0:
            res.findings.append(
                Finding(
                    "data_flow",
                    f"flow:pay:{pf}:silent",
                    "red",
                    f"{pf}: платежей из стора за вчера нет при норме ~{median(base_n):.0f} в день",
                    segment=pf,
                    metric="payments",
                    day=yday.isoformat(),
                    value=0,
                    baseline=median(base_n),
                    deviation=-1.0,
                    detail="провайдер перестал выгружать данные или платежи реально пропали — сверьте кабинет магазина",
                )
            )
            continue
        if len(shares) < 5 or n_y < pc["min_payments_per_day"]:
            continue
        share, norm = seen.get((yday, pf), 0.0) / n_y, median(shares)
        missing_usd = max(0.0, (norm - share) * usd_y)
        deviated = (norm - share) * 100 >= pc["share_drop_pp"] and missing_usd >= pc["min_missing_usd"]
        chronic_usd = max(0.0, (1 - share) * usd_y)
        chronic = share < pc["floor_share"] and chronic_usd >= pc["min_missing_usd"]
        if deviated or chronic:
            worst = min(
                (
                    (seen_v.get((yday, pf, v), 0.0) / n, v)
                    for (d, p, v), (n, _u) in fact_v.items()
                    if d == yday and p == pf and n >= 2
                ),
                default=None,
            )
            hint = f"хуже всего версия {worst[1]} ({worst[0] * 100:.0f}% дошло)" if worst else ""
            lies = (
                "платежи стора в норме, а событий меньше — теряет аналитика (деньги считать по отчёту стора, Q-01)"
                if usd_y >= 0.7 * (median([fact[(d, pf)][1] for d in prev if (d, pf) in fact]) or usd_y)
                else "упали и платежи стора, и события — проверьте выгрузку провайдера и релиз"
            )
            if deviated:
                level = "red" if (norm - share) * 100 >= 2 * pc["share_drop_pp"] else "yellow"
                title = (
                    f"{pf}: аналитика увидела {share * 100:.0f}% платежей стора против нормы {norm * 100:.0f}% "
                    f"— недобор ≈ ${missing_usd:.0f} за день"
                )
                key = f"flow:pay:{pf}:share"
            else:  # nothing changed, the loss has simply always been there
                level = "yellow"
                title = (
                    f"{pf}: аналитика видит только {share * 100:.0f}% платежей стора, и так уже две недели "
                    f"— недобор ≈ ${chronic_usd:.0f} в день"
                )
                key = f"flow:pay:{pf}:chronic"
            res.findings.append(
                Finding(
                    "data_flow",
                    key,
                    level,
                    title,
                    segment=pf,
                    metric="payment_share",
                    day=yday.isoformat(),
                    value=share,
                    baseline=norm,
                    deviation=(share - norm) / norm if norm else None,
                    detail="; ".join(x for x in (hint, lies) if x),
                )
            )

    # ---- hourly flow: holes against the usual volume of the same hour
    for name, rows in (("события", h_events), ("инсталлы", h_installs)):
        hi = {n: i for i, n in enumerate(rows.columns)}
        by: dict[tuple[date, int], float] = {
            (to_date(r[hi["event_date"]]), int(num(r[hi["h"]]))): num(r[hi["n"]]) for r in rows.rows
        }
        holes, checked = [], 0
        for h in range(24):
            base = [by.get((d, h), 0.0) for d in prev]
            if median(base) < hc["min_hour_baseline"]:
                continue
            checked += 1
            if by.get((yday, h), 0.0) <= hc["hole_ratio"] * median(base):
                holes.append(h)
        res.measured.append({"stream": f"поток · {name}", "hours_checked": checked, "holes": len(holes)})
        if len(holes) >= int(hc["min_hole_hours"]):
            span = ", ".join(f"{h:02d}:00" for h in holes[:8])
            res.findings.append(
                Finding(
                    "data_flow",
                    f"flow:hours:{name}",
                    "red" if len(holes) >= hc["red_hours"] else "yellow",
                    f"{name}: часов-дыр за вчера — {len(holes)} ({span})",
                    segment=name,
                    metric="hour_holes",
                    day=yday.isoformat(),
                    value=len(holes),
                    detail="события или установки за эти часы не доехали или упала выгрузка",
                )
            )

    # ---- daily services
    for key, (title, _sql) in SERVICES_SQL.items():
        series = _daily(services[key].rows, services[key].columns, "v")
        base = [series[d] for d in prev if d in series]
        v = series.get(yday, 0.0)
        res.measured.append({"stream": f"сервис · {title}", "fact": v, "norm": median(base) if base else None})
        if len(base) < 5 or median(base) < sc["min_baseline"]:
            continue
        med = median(base)
        drop = (med - v) / med
        if v == 0 or drop >= sc["red_drop"]:
            level = "red"
        elif drop >= sc["yellow_drop"]:
            level = "yellow"
        else:
            continue
        res.findings.append(
            Finding(
                "data_flow",
                f"flow:svc:{key}",
                level,
                f"{title}: за вчера {v:.0f} против нормы {med:.0f} ({pct(-drop)})",
                segment=title,
                metric=key,
                day=yday.isoformat(),
                value=v,
                baseline=med,
                deviation=-drop,
                detail="данные не пришли или просели" if v == 0 else "просадка выгрузки: проверьте сервис-источник",
            )
        )
    return res.finish()


# ------------------------------------------------------------------ 3. living matchmaking
MM_DAY_SQL = """
SELECT e.event_date AS d, e.country AS country
     , COUNT(DISTINCT e.user_id) AS players
     , COUNT(DISTINCT CASE WHEN u.install_date >= e.event_date - INTERVAL '{newbie} day' THEN e.user_id END) AS newbies
FROM events e JOIN users u ON u.user_id = e.user_id
WHERE e.event_name = 'match_start'
  AND e.event_date >= CURRENT_DATE - INTERVAL '{days} day' AND e.event_date <= CURRENT_DATE - INTERVAL '1 day'
GROUP BY e.event_date, e.country
"""
MM_HOUR_SQL = """
SELECT e.event_date AS d, e.country AS country, EXTRACT(HOUR FROM e.event_ts) AS h
     , COUNT(DISTINCT e.user_id) AS players
     , COUNT(DISTINCT CASE WHEN u.install_date >= e.event_date - INTERVAL '{newbie} day' THEN e.user_id END) AS newbies
FROM events e JOIN users u ON u.user_id = e.user_id
WHERE e.event_name = 'match_start'
  AND e.event_date >= CURRENT_DATE - INTERVAL '{days} day' AND e.event_date <= CURRENT_DATE - INTERVAL '1 day'
GROUP BY e.event_date, e.country, EXTRACT(HOUR FROM e.event_ts)
"""


async def matchmaking(data: Any, today: date, cfg: dict[str, Any]) -> CheckResult:
    c = cfg["matchmaking"]
    days = int(c["baseline_days"]) + 2
    yday = today - timedelta(days=1)
    prev = [yday - timedelta(days=k) for k in range(1, int(c["baseline_days"]) + 1)]
    pd_, eh = c["players_drop"], c["emptiest_hour_drop"]
    res = CheckResult(
        "matchmaking",
        c["title"],
        c["cadence"],
        rules=[
            "Хватает ли игроков для сбора боёв по регионам — отдельно по всем очередям и по очереди новичков (их населённость зависит от потока инсталлов).",
            f"База — медиана {c['baseline_days']} дней. Алерт: игроков стало на {pd_['yellow'] * 100:.0f}%+ меньше, самый пустой час просел на {eh['yellow'] * 100:.0f}%+, ожидание выросло вдвое или доля найденных матчей упала на 5+ п.п.",
            "Просадка очереди новичков — сигнал проверить закуп в регионе. Если всё в норме — молчим.",
        ],
    )
    res.notes.append(
        "В демо-событиях нет событий очереди: медианное ожидание матча и доля найденных матчей не измеряются (правила готовы для реальных данных)."
    )
    region_of = {cn: r for r, cs in c["regions"].items() for cn in cs}
    try:
        day_rows = await data.run(MM_DAY_SQL.format(days=days, newbie=c["newbie_days"]), limit=20000)
        hour_rows = await data.run(MM_HOUR_SQL.format(days=days, newbie=c["newbie_days"]), limit=50000)
    except (QueryFailed, QueryRejected) as exc:
        res.error = str(exc)[:300]
        return res.finish()
    if not day_rows.rows:
        res.status = "no_data"
        res.notes.insert(
            0, "В игре нет событий матчей (режимы и сундуки есть не во всех играх, Q-09): проверка не применяется."
        )
        return res
    di = {n: i for i, n in enumerate(day_rows.columns)}
    hi = {n: i for i, n in enumerate(hour_rows.columns)}
    players: dict[tuple[str, str, date], float] = defaultdict(float)  # (region, queue, day)
    for r in day_rows.rows:
        region = region_of.get(str(r[di["country"]]))
        if region:
            players[(region, "все очереди", to_date(r[di["d"]]))] += num(r[di["players"]])
            players[(region, "очередь новичков", to_date(r[di["d"]]))] += num(r[di["newbies"]])
    hourly: dict[tuple[str, str, date, int], float] = defaultdict(float)
    for r in hour_rows.rows:
        region = region_of.get(str(r[hi["country"]]))
        if region:
            d, h = to_date(r[hi["d"]]), int(num(r[hi["h"]]))
            hourly[(region, "все очереди", d, h)] += num(r[hi["players"]])
            hourly[(region, "очередь новичков", d, h)] += num(r[hi["newbies"]])
    for region in c["regions"]:
        for queue in ("все очереди", "очередь новичков"):
            series = {d: players.get((region, queue, d), 0.0) for d in prev}
            base = list(series.values())
            now = players.get((region, queue, yday), 0.0)

            def minimum(d: date, region: str = region, queue: str = queue) -> float:
                return min(hourly.get((region, queue, d, h), 0.0) for h in range(24))

            res.measured.append(
                {"region": region, "queue": queue, "players": now, "norm": median(base), "emptiest_hour": minimum(yday)}
            )
            if median(base) < c["min_baseline_players"]:
                continue
            drop = (median(base) - now) / median(base)
            if drop >= pd_["yellow"]:
                res.findings.append(
                    Finding(
                        "matchmaking",
                        f"mm:{region}:{queue}:players",
                        "red" if drop >= pd_["red"] else "yellow",
                        f"{region} · {queue}: игроков в матчмейкинге {now:.0f} против нормы {median(base):.0f} ({pct(-drop)})",
                        segment=f"{region} · {queue}",
                        metric="players",
                        day=yday.isoformat(),
                        value=now,
                        baseline=median(base),
                        deviation=-drop,
                        detail="очередь новичков пустеет — проверьте закуп в регионе"
                        if queue == "очередь новичков"
                        else "игроков стало меньше — бои собираются дольше",
                    )
                )
            base_h = [minimum(d) for d in prev]
            if median(base_h) >= max(2, c["min_baseline_players"] / 8):
                drop_h = (median(base_h) - minimum(yday)) / median(base_h)
                if drop_h >= eh["yellow"]:
                    res.findings.append(
                        Finding(
                            "matchmaking",
                            f"mm:{region}:{queue}:hour",
                            "red" if drop_h >= eh["red"] else "yellow",
                            f"{region} · {queue}: самый пустой час — {minimum(yday):.0f} игроков против нормы {median(base_h):.0f} ({pct(-drop_h)})",
                            segment=f"{region} · {queue}",
                            metric="emptiest_hour",
                            day=yday.isoformat(),
                            value=minimum(yday),
                            baseline=median(base_h),
                            deviation=-drop_h,
                            detail="в самый тихий час бою не из кого собраться",
                        )
                    )
    return res.finish()


CHECKS = {"ua_cohorts": ua_cohorts, "data_flow": data_flow, "matchmaking": matchmaking}


async def run_checks(data: Any, today: date | None = None, only: list[str] | None = None) -> list[CheckResult]:
    today = today or date.today()
    cfg = load_config()
    results = []
    for cid in only or CHECK_IDS:
        results.append(await CHECKS[cid](data, today, cfg))
    return results


def finding_keys(checks: list[dict[str, Any]]) -> set[str]:
    return {f["key"] for c in checks for f in c.get("findings", [])}


_KEY_SAFE = re.compile(r"[^\w:.\-]+")
