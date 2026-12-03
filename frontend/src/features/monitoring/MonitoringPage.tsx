import clsx from "clsx";
import { ArrowDownRight, ArrowUpRight, Check, Eye, Folder, RefreshCw, Sun } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { PageBody } from "../../layout/AppShell";
import { useI18n, type TKey } from "../../shared/i18n";
import { Badge, Button, Card, EmptyState, PageHeader, PageSpinner, Tabs, useToast, type Tone } from "../../shared/ui";
import { useCan } from "../auth/AuthProvider";
import { useDashboards } from "../bi/api";
import { useProject } from "../projects/ProjectProvider";
import { ChecksView } from "./ChecksView";
import { useDecideTrend, useLatestRun, useRunMonitoring, type CheckResult, type Signal } from "./api";
import s from "./monitoring.module.css";

const STATUS_TONE: Record<Signal["status"], Tone> = { red: "neg", watch: "warn", ok: "pos", no_data: "neutral" };
const MONEY = /revenue|arpu|ltv|cpi|spend|arppu|arpdau|avg_check/;
const PCT = /retention|conversion|roas/;

function fmtValue(metric: string, v: number | null | undefined): string {
  if (v == null) return "—";
  if (PCT.test(metric)) return `${(v * 100).toFixed(1)}%`;
  if (MONEY.test(metric)) return `$${v.toLocaleString("ru-RU", { maximumFractionDigits: 2 })}`;
  return v.toLocaleString("ru-RU", { maximumFractionDigits: Math.abs(v) < 10 ? 2 : 0 });
}

const pct = (v: number | null | undefined) => (v == null ? "—" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`);

/** Weekly series with the 80% band of the norm: the fact next to its expectation. */
function Spark({ sig }: { sig: Signal }) {
  const pts = sig.series;
  if (pts.length < 2) return null;
  const vals = [...pts.map((p) => p.value), sig.low ?? 0, sig.high ?? 0];
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const W = 160;
  const H = 40;
  const x = (i: number) => (i / (pts.length - 1)) * (W - 4) + 2;
  const y = (v: number) => H - 3 - ((v - lo) / (hi - lo || 1)) * (H - 6);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  return (
    <svg className={s.spark} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={sig.label}>
      {sig.low != null && sig.high != null && (
        <rect x={0} y={y(sig.high)} width={W} height={Math.max(1, y(sig.low) - y(sig.high))} className={s.band} />
      )}
      <path d={line} className={clsx(s.line, sig.bad && s.lineBad)} />
      <circle
        cx={x(pts.length - 1)}
        cy={y(pts[pts.length - 1].value)}
        r={3}
        className={clsx(s.dot, sig.bad && s.dotBad)}
      />
    </svg>
  );
}

function SignalCard({ sig, canDecide, projectId }: { sig: Signal; canDecide: boolean; projectId: string }) {
  const { t } = useI18n();
  const toast = useToast();
  const decide = useDecideTrend(projectId);
  const act = (status: "watching" | "closed", resolution: "" | "seasonal" | "expected" | "resolved" = "") =>
    sig.trend_id &&
    decide.mutate(
      { id: sig.trend_id, body: { status, resolution, note: "" } },
      { onSuccess: () => toast.success(t("monitoring.decided")), onError: (e) => toast.error(e.message) },
    );
  return (
    <div className={clsx(s.card, sig.bad && s.cardBad)}>
      <div className={s.cardHead}>
        {sig.direction === "up" ? <ArrowUpRight size={18} aria-hidden /> : <ArrowDownRight size={18} aria-hidden />}
        <strong>{sig.label}</strong>
        {sig.layer && <Badge tone="violet">{t(`monitoring.layers.${sig.layer}` as TKey)}</Badge>}
        <Badge tone={STATUS_TONE[sig.status]}>{t(`monitoring.status.${sig.status}` as TKey)}</Badge>
        {sig.trend_status && sig.trend_status !== "open" && (
          <Badge tone="info">{t(`monitoring.trend.${sig.trend_status}` as TKey)}</Badge>
        )}
        <span style={{ flex: 1 }} />
        <Spark sig={sig} />
      </div>
      <div className={s.numbers}>
        <span>
          {t("monitoring.fact")}: <b>{fmtValue(sig.metric, sig.fact)}</b>
        </span>
        <span>
          {t("monitoring.norm")}: {fmtValue(sig.metric, sig.norm)} ({fmtValue(sig.metric, sig.low)} …{" "}
          {fmtValue(sig.metric, sig.high)})
        </span>
        <span className={clsx(sig.bad ? s.neg : s.pos)}>
          {pct(sig.deviation)} · {sig.delta != null && sig.delta > 0 ? "+" : ""}
          {fmtValue(sig.metric, sig.delta)}
        </span>
        <span className="muted">
          {t("monitoring.streak", { n: sig.weeks_outside, since: sig.since ?? "—" })} · {t("monitoring.cumulative")}:{" "}
          {fmtValue(sig.metric, sig.cumulative)}
        </span>
      </div>
      {sig.segments.length > 0 && (
        <div className={s.segments}>
          <span className="muted">
            {sig.segments_consistent ? t("monitoring.segmentsSame") : t("monitoring.segmentsMixed")}
          </span>
          {sig.segments.map((g) => (
            <span key={`${g.dimension}:${g.value}`} className={s.segment}>
              {g.value} <b className={g.deviation < 0 ? s.down : s.up}>{pct(g.deviation)}</b>
            </span>
          ))}
        </div>
      )}
      {sig.chain.length > 0 && (
        <details className={s.chain}>
          <summary>{t("monitoring.chain", { n: sig.chain.length })}</summary>
          <ul>
            {sig.chain.map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
        </details>
      )}
      {canDecide && sig.trend_id && (
        <div className={s.actions}>
          <Button size="sm" icon={<Eye size={14} />} onClick={() => act("watching")}>
            {t("monitoring.watch")}
          </Button>
          <Button size="sm" icon={<Sun size={14} />} onClick={() => act("closed", "seasonal")}>
            {t("monitoring.closeSeasonal")}
          </Button>
          <Button size="sm" icon={<Check size={14} />} onClick={() => act("closed", "expected")}>
            {t("monitoring.closeExpected")}
          </Button>
        </div>
      )}
    </div>
  );
}

export function MonitoringPage() {
  const { t } = useI18n();
  const toast = useToast();
  const can = useCan();
  const { project } = useProject();
  const latest = useLatestRun(project?.id);
  const runM = useRunMonitoring(project?.id);
  const boards = useDashboards(project?.id ?? null);
  const monitoringBoards = (boards.data ?? []).filter((d) => d.folder === "monitoring");
  const canDecide = can("ai:sql", project?.id);
  const [tab, setTab] = useState<"slow" | CheckResult["id"]>("slow");

  if (!project) return <PageSpinner />;
  const run = latest.data;
  const signals = ((run?.signals ?? []) as unknown as Signal[]).filter((x) => !x.suppressed);
  const worse = signals.filter((x) => (x.status === "red" || x.status === "watch") && x.bad);
  const better = signals.filter((x) => (x.status === "red" || x.status === "watch") && !x.bad);
  const calm = signals.filter((x) => x.status === "ok" || x.status === "no_data");

  return (
    <PageBody>
      <div className={s.wrap}>
        <PageHeader
          title={t("monitoring.title")}
          subtitle={t("monitoring.subtitle")}
          actions={
            <Button
              variant="primary"
              icon={<RefreshCw size={16} />}
              loading={runM.isPending}
              onClick={() => runM.mutate(undefined, { onError: (e) => toast.error(e.message) })}
            >
              {t("monitoring.run")}
            </Button>
          }
        />
        {monitoringBoards.length > 0 && (
          <div className={s.boards}>
            <Folder size={14} aria-hidden /> {t("monitoring.boards")}:
            {monitoringBoards.map((d) => (
              <Link key={d.id} to={`/bi?d=${d.id}`} className={s.boardLink}>
                {d.title}
              </Link>
            ))}
          </div>
        )}
        {latest.isPending ? (
          <PageSpinner />
        ) : !run ? (
          <Card>
            <EmptyState
              icon={<RefreshCw size={24} />}
              title={t("monitoring.empty")}
              description={t("monitoring.emptyText")}
            />
          </Card>
        ) : (
          <>
            <Tabs
              variant="pills"
              value={tab}
              onChange={(k) => setTab(k as typeof tab)}
              items={[
                { key: "slow" as const, label: t("monitoring.tabs.slow"), count: worse.length || undefined },
                ...((run.checks ?? []) as unknown as CheckResult[]).map((c) => ({
                  key: c.id,
                  label: t(`monitoring.tabs.${c.id}` as TKey),
                  count: c.findings.length || undefined,
                })),
              ]}
            />
            {tab === "slow" ? (
              <>
                <div className={s.summary}>
                  <span>{t("monitoring.week", { week: run.week })}</span>
                  <Badge tone="neg">
                    {t("monitoring.status.red")}: {run.summary.red ?? 0}
                  </Badge>
                  <Badge tone="warn">
                    {t("monitoring.status.watch")}: {run.summary.watch ?? 0}
                  </Badge>
                  <Badge tone="pos">
                    {t("monitoring.status.ok")}: {run.summary.ok ?? 0}
                  </Badge>
                  <span className="muted">{t("monitoring.rule")}</span>
                </div>
                <Card title={t("monitoring.worse", { n: worse.length })}>
                  {worse.length === 0 ? (
                    <p className="muted">{t("monitoring.nothing")}</p>
                  ) : (
                    <div className={s.list}>
                      {worse.map((x) => (
                        <SignalCard key={x.metric} sig={x} canDecide={canDecide} projectId={project.id} />
                      ))}
                    </div>
                  )}
                </Card>
                <Card title={t("monitoring.better", { n: better.length })}>
                  <div className={s.list}>
                    {better.map((x) => (
                      <SignalCard key={x.metric} sig={x} canDecide={canDecide} projectId={project.id} />
                    ))}
                  </div>
                </Card>
                <Card title={t("monitoring.calm", { n: calm.length })}>
                  <div className={s.calm}>
                    {calm.map((x) => (
                      <span key={x.metric} className={s.calmItem} title={t(`monitoring.status.${x.status}` as TKey)}>
                        {x.label} <b>{fmtValue(x.metric, x.fact)}</b> <span className="muted">{pct(x.deviation)}</span>
                      </span>
                    ))}
                  </div>
                </Card>
              </>
            ) : (
              ((run.checks ?? []) as unknown as CheckResult[])
                .filter((c) => c.id === tab)
                .map((c) => <ChecksView key={c.id} check={c} />)
            )}
          </>
        )}
      </div>
    </PageBody>
  );
}
