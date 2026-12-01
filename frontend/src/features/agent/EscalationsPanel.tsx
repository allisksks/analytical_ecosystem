import clsx from "clsx";
import { CheckCheck, Hand } from "lucide-react";
import { useI18n, type TKey } from "../../shared/i18n";
import { Badge, Button, Card, EmptyState, KpiTile, Skeleton, useToast } from "../../shared/ui";
import { useProject } from "../projects/ProjectProvider";
import { useEscalations, useInsights, useResolveEscalation } from "./api";
import s from "./agent.module.css";

const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);

/** Analyst view: escalations routed by the agent (skill E2) and what the journal says about the agent (F1). */
export function EscalationsPanel({ selected }: { selected?: string | null }) {
  const { t } = useI18n();
  const toast = useToast();
  const { project } = useProject();
  const queue = useEscalations(project?.id, true);
  const insights = useInsights(project?.id, true);
  const resolve = useResolveEscalation();

  const act = (id: string, status: "taken" | "resolved") =>
    resolve.mutate(
      { id, status },
      { onSuccess: () => toast.success(t(`agent.esc.${status}` as TKey)), onError: (e) => toast.error(e.message) },
    );

  const ins = insights.data;
  return (
    <div className={s.wrap}>
      <Card title={t("agent.insightsTitle")}>
        {ins ? (
          <div className={s.kpis}>
            <KpiTile label={t("agent.kpi.total")} value={ins.total} />
            <KpiTile label={t("agent.kpi.autonomy")} value={pct(ins.autonomy)} />
            <KpiTile label={t("agent.kpi.escalated")} value={ins.outcomes.escalate ?? 0} />
            <KpiTile label={t("agent.kpi.satisfaction")} value={pct(ins.satisfaction)} />
            <KpiTile
              label={t("agent.kpi.speed")}
              value={ins.avg_elapsed_ms == null ? "—" : `${(ins.avg_elapsed_ms / 1000).toFixed(1)} с`}
            />
          </div>
        ) : (
          <Skeleton height={72} />
        )}
        {ins && ins.top_rules.length > 0 && (
          <div className={s.rules} style={{ marginTop: 12 }}>
            {ins.top_rules.map(([code, n]) => (
              <span key={code} className={s.rule}>
                <b>{code}</b> × {n}
              </span>
            ))}
          </div>
        )}
      </Card>

      <Card title={t("agent.queueTitle")}>
        <p className={s.intro}>{t("agent.queueIntro")}</p>
        {queue.isLoading && <Skeleton height={80} />}
        {queue.data && queue.data.length === 0 && (
          <EmptyState
            icon={<CheckCheck size={24} />}
            title={t("agent.queueEmpty")}
            description={t("agent.queueEmptyText")}
          />
        )}
        <div className={s.queue}>
          {queue.data?.map((r) => {
            const esc = (r.escalation ?? {}) as { reason?: string; suggested_next_step?: string; done?: string[] };
            return (
              <div key={r.id} className={clsx(s.queueItem, selected === r.id && s.selected)}>
                <strong>{r.question}</strong>
                <div className={s.queueMeta}>
                  <Badge tone={r.escalation_status === "open" ? "warn" : "info"}>
                    {t(`agent.esc.status.${r.escalation_status}` as TKey)}
                  </Badge>
                  <span>{new Date(r.created_at).toLocaleString()}</span>
                  <span>· {r.channel}</span>
                  {r.rules.map((c) => (
                    <Badge key={c} tone="violet" mono>
                      {c}
                    </Badge>
                  ))}
                </div>
                <div className={s.why}>
                  <strong>{t("agent.why")}</strong> {esc.reason ?? r.reason}
                </div>
                {esc.suggested_next_step && (
                  <span className="muted">{t("agent.nextStep", { v: esc.suggested_next_step })}</span>
                )}
                {esc.done && esc.done.length > 0 && (
                  <details className={s.details}>
                    <summary>{t("agent.doneSteps", { n: esc.done.length })}</summary>
                    <ol className={s.trace}>
                      {esc.done.map((d, i) => (
                        <li key={i}>
                          <span />
                          <span className={s.stepDetail} style={{ gridColumn: "2 / 4" }}>
                            {d}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </details>
                )}
                <div className={s.footer}>
                  {r.escalation_status === "open" && (
                    <Button size="sm" icon={<Hand size={14} />} onClick={() => act(r.id, "taken")}>
                      {t("agent.esc.take")}
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="primary"
                    icon={<CheckCheck size={14} />}
                    onClick={() => act(r.id, "resolved")}
                  >
                    {t("agent.esc.resolve")}
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      </Card>
    </div>
  );
}
