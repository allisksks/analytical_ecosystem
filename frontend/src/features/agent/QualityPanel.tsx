import clsx from "clsx";
import { AlertTriangle, CheckCheck } from "lucide-react";
import { useCallback, useState } from "react";
import { EChart } from "../../shared/charts/EChart";
import type { ChartTheme } from "../../shared/charts/theme";
import { useI18n, type TKey } from "../../shared/i18n";
import { Badge, Button, Card, EmptyState, Modal, Skeleton, Table, type Tone } from "../../shared/ui";
import { useProject } from "../projects/ProjectProvider";
import { useAgentRun, useQuality, type Quality, type QualityMetric } from "./api";
import q from "./quality.module.css";

const PERIODS = [7, 30, 90];
const STATUS_TONE: Record<string, Tone> = { ok: "pos", warn: "warn", bad: "neg", low: "neutral", nodata: "neutral" };

const fmt = (m: QualityMetric, v: number | null) =>
  v == null ? "—" : m.unit === "s" ? `${v.toFixed(1)} с` : `${Math.round(v * 100)}%`;
const when = (iso: string) => new Date(iso).toLocaleString();

function MetricCard({ m }: { m: QualityMetric }) {
  const { t } = useI18n();
  const arrow = m.delta == null || m.delta === 0 ? "" : m.delta > 0 ? "▲" : "▼";
  const delta =
    m.delta == null
      ? t("agent.quality.noPrev")
      : m.unit === "s"
        ? `${arrow} ${Math.abs(m.delta).toFixed(1)} с`
        : `${arrow} ${Math.abs(Math.round(m.delta * 100))} ${t("agent.quality.pp")}`;
  const title = [
    m.measures,
    `${t("agent.quality.why")}: ${m.why}`,
    `${t("agent.quality.formula")}: ${m.formula}`,
    m.better,
  ].join("\n\n");
  return (
    <div className={clsx(q.metric, q[m.status])} title={title}>
      <div className={q.name}>
        <span>{m.name}</span>
        <Badge tone={STATUS_TONE[m.status]}>{t(`agent.quality.status.${m.status}` as TKey)}</Badge>
      </div>
      <div className={q.value}>{fmt(m, m.value)}</div>
      <div className={q.sub}>
        {t("agent.quality.target")}: {m.direction === "lower" ? "≤" : "≥"} {fmt(m, m.target)} ·{" "}
        {t("agent.quality.asIs")}: {m.as_is}
      </div>
      <div className={clsx(q.sub, m.improved === true && q.trendGood, m.improved === false && q.trendBad)}>
        {delta} · {t("agent.quality.sample", { n: m.n })}
      </div>
    </div>
  );
}

const area = (th: ChartTheme) => ({
  left: 44,
  right: 16,
  top: 36,
  bottom: 28,
  containLabel: false,
  borderColor: th.line,
});

function DailyChart({ d }: { d: Quality }) {
  const { t } = useI18n();
  const build = useCallback(
    (th: ChartTheme) => ({
      textStyle: { fontFamily: th.font, color: th.ink2 },
      tooltip: { trigger: "axis" },
      legend: { top: 0, left: "center", itemGap: 12, textStyle: { color: th.ink2 } },
      grid: area(th),
      xAxis: { type: "category", data: d.series.map((x) => x.date.slice(5)), axisLabel: { color: th.ink3 } },
      yAxis: { type: "value", axisLabel: { color: th.ink3 }, splitLine: { lineStyle: { color: th.line } } },
      series: [
        ...(["answer", "clarify", "escalate", "refuse"] as const).map((k, i) => ({
          name: t(`agent.quality.outcome.${k}` as TKey),
          type: "bar",
          stack: "o",
          data: d.series.map((x) => x[k]),
          itemStyle: { color: th.palette[i] },
        })),
        {
          name: t("agent.quality.failed"),
          type: "line",
          data: d.series.map((x) => x.failed),
          itemStyle: { color: "#d64545" },
          lineStyle: { width: 2 },
        },
      ],
    }),
    [d, t],
  );
  return <EChart build={build} height={260} label={t("agent.quality.chartDaily")} />;
}

function TimeChart({ d }: { d: Quality }) {
  const { t } = useI18n();
  const target = d.metrics.find((m) => m.key === "time_p90");
  const build = useCallback(
    (th: ChartTheme) => ({
      textStyle: { fontFamily: th.font, color: th.ink2 },
      tooltip: { trigger: "axis" },
      grid: area(th),
      xAxis: { type: "category", data: d.series.map((x) => x.date.slice(5)), axisLabel: { color: th.ink3 } },
      yAxis: { type: "value", name: "c", axisLabel: { color: th.ink3 }, splitLine: { lineStyle: { color: th.line } } },
      series: [
        {
          name: "p90",
          type: "line",
          connectNulls: true,
          data: d.series.map((x) => x.p90),
          itemStyle: { color: th.brand },
          markLine: target
            ? {
                symbol: "none",
                label: { formatter: `${t("agent.quality.target")} ${target.target} c`, color: th.ink3 },
                lineStyle: { color: "#1a9d63", type: "dashed" },
                data: [
                  { yAxis: target.target },
                  { yAxis: target.warn, lineStyle: { color: "#d99a1a", type: "dotted" } },
                ],
              }
            : undefined,
        },
      ],
    }),
    [d, t, target],
  );
  return <EChart build={build} height={260} label={t("agent.quality.chartTime")} />;
}

function RunModal({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { t } = useI18n();
  const run = useAgentRun(id);
  const trace = ((run.data?.reply as { trace?: { skill: string; name: string; status: string; detail: string }[] })
    ?.trace ?? []) as { skill: string; name: string; status: string; detail: string }[];
  return (
    <Modal open={!!id} title={t("agent.quality.runTitle")} onClose={onClose} size="lg">
      {run.isLoading && <Skeleton height={80} />}
      {run.data && (
        <div className={q.list}>
          <strong>{run.data.question}</strong>
          <span className={q.note}>
            {when(run.data.created_at)} · {run.data.outcome} · {run.data.reason}
          </span>
          <ol className={q.list}>
            {trace.map((st, i) => (
              <li key={i}>
                <Badge tone={st.status === "fail" ? "neg" : st.status === "warn" ? "warn" : "pos"} mono>
                  {st.skill}
                </Badge>
                <span>{st.name}</span>
                <span className={q.cause}>{st.detail}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </Modal>
  );
}

/** Dashboard of the agent's own work: metrics against targets, failures by stage, what needs a human. */
export function QualityPanel() {
  const { t } = useI18n();
  const { project } = useProject();
  const [days, setDays] = useState(30);
  const [open, setOpen] = useState<string | null>(null);
  const res = useQuality(project?.id, days, true);
  const d = res.data;
  if (res.isLoading || !d) return <Skeleton height={240} />;

  const attention = d.needs_human.overdue + d.recurring_failures.length;
  return (
    <div className={q.grid} style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <div className={q.head}>
        <div className={q.fresh}>
          <span>
            {t("agent.quality.period", {
              from: when(d.window.from).split(",")[0],
              to: when(d.window.to).split(",")[0],
            })}
          </span>
          <span>
            · {t("agent.quality.lastRun")}: {d.freshness.last_run_at ? when(d.freshness.last_run_at) : "—"}
          </span>
          <span>· {d.freshness.source}</span>
          {d.freshness.demo_runs > 0 && (
            <Badge tone="warn" title={t("agent.quality.demoHint")}>
              {t("agent.quality.demo", { n: d.freshness.demo_runs })}
            </Badge>
          )}
        </div>
        <div className={q.period}>
          {PERIODS.map((p) => (
            <Button key={p} size="sm" variant={p === days ? "primary" : "ghost"} onClick={() => setDays(p)}>
              {p} {t("agent.quality.days")}
            </Button>
          ))}
        </div>
      </div>

      {attention > 0 ? (
        <div className={q.attention} role="status">
          <AlertTriangle size={16} aria-hidden />{" "}
          {t("agent.quality.attention", {
            overdue: d.needs_human.overdue,
            open: d.needs_human.open_escalations,
            rec: d.recurring_failures.length,
          })}
        </div>
      ) : (
        <EmptyState icon={<CheckCheck size={22} />} title={t("agent.quality.allClear")} description="" />
      )}

      <div className={q.grid}>
        {d.metrics.map((m) => (
          <MetricCard key={m.key} m={m} />
        ))}
      </div>

      <div className={q.charts}>
        <Card title={t("agent.quality.chartDaily")}>
          <DailyChart d={d} />
        </Card>
        <Card title={t("agent.quality.chartTime")}>
          <TimeChart d={d} />
        </Card>
      </div>

      <div className={q.two}>
        <Card title={t("agent.quality.failuresTitle", { n: d.failure_total })}>
          {d.failures_by_stage.length === 0 ? (
            <p className={q.note}>{t("agent.quality.noFailures")}</p>
          ) : (
            <ul className={q.list}>
              {d.failures_by_stage.map((x) => (
                <li key={x.stage}>
                  <Badge tone="neg">{x.count}</Badge> {x.stage}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title={t("agent.quality.recurring")}>
          {d.recurring_failures.length === 0 ? (
            <p className={q.note}>{t("agent.quality.noRecurring")}</p>
          ) : (
            <ul className={q.list}>
              {d.recurring_failures.map((x) => (
                <li key={x.signature}>
                  <Badge tone="warn">× {x.count}</Badge> {x.signature}
                  <span className={q.note}>
                    {t("agent.quality.since")} {when(x.since)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card title={t("agent.quality.failuresLog")}>
        <Table compact clickable maxHeight={360}>
          <thead>
            <tr>
              <th>{t("agent.quality.col.time")}</th>
              <th>{t("agent.quality.col.question")}</th>
              <th>{t("agent.quality.col.stage")}</th>
              <th>{t("agent.quality.col.cause")}</th>
              <th>{t("agent.quality.col.human")}</th>
            </tr>
          </thead>
          <tbody>
            {d.failures.map((f) => (
              <tr key={f.run_id} onClick={() => setOpen(f.run_id)}>
                <td>{when(f.at)}</td>
                <td>{f.question}</td>
                <td>
                  <Badge tone="neg" mono>
                    {f.stage}
                  </Badge>{" "}
                  {f.stage_name}
                </td>
                <td className={q.cause}>{f.cause}</td>
                <td>{f.needs_human ? <Badge tone="warn">{t("agent.quality.needsHuman")}</Badge> : "—"}</td>
              </tr>
            ))}
          </tbody>
        </Table>
        <p className={q.note}>{t("agent.quality.logHint")}</p>
      </Card>

      <Card title={t("agent.quality.humanTitle", { n: d.needs_human.open_escalations })}>
        {d.needs_human.items.length === 0 ? (
          <p className={q.note}>{t("agent.quality.noQueue")}</p>
        ) : (
          <ul className={q.list}>
            {d.needs_human.items.map((x) => (
              <li key={x.run_id}>
                <Badge tone={x.overdue ? "neg" : "info"}>
                  {Math.round(x.age_hours)} {t("agent.quality.hours")}
                </Badge>
                <span>{x.question}</span>
                <span className={q.note}>{x.reason}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <p className={q.note}>
        {t("agent.quality.consistency", { n: d.consistency.journal_runs, sum: d.consistency.sum_of_outcomes })}
      </p>
      <RunModal id={open} onClose={() => setOpen(null)} />
    </div>
  );
}
