import clsx from "clsx";
import {
  BookOpen,
  Bot,
  ChevronRight,
  CircleHelp,
  Database,
  LayoutDashboard,
  RotateCcw,
  Send,
  ShieldAlert,
  ThumbsDown,
  ThumbsUp,
  UserRoundCheck,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { buildOption } from "../../shared/charts/buildOption";
import { EChart } from "../../shared/charts/EChart";
import type { ChartTheme } from "../../shared/charts/theme";
import { useI18n, type TKey } from "../../shared/i18n";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBox,
  IconButton,
  Markdown,
  Spinner,
  Textarea,
  useToast,
  type Tone,
} from "../../shared/ui";
import { ResultTable } from "../../shared/ui";
import { useProject } from "../projects/ProjectProvider";
import { chartData } from "./chart";
import { useAgentAsk, useAgentFeedback, useAgentStatus, useBuildReport, type AgentReply } from "./api";
import s from "./agent.module.css";

interface Turn {
  question: string;
  reply?: AgentReply;
  error?: string;
  loading: boolean;
  rating?: -1 | 1;
}

const EXAMPLES: TKey[] = ["agent.example1", "agent.example2", "agent.example3", "agent.example4"];
const OUTCOME_TONE: Record<string, Tone> = { answer: "pos", clarify: "info", escalate: "warn", refuse: "neg" };
const STEP_TONE: Record<string, Tone> = { ok: "pos", warn: "warn", fail: "neg", skip: "neutral" };

const newConversation = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID().replaceAll("-", "")
    : String(Date.now());

function AnswerChart({ reply }: { reply: AgentReply }) {
  const { t, locale } = useI18n();
  const data = chartData(reply);
  const viz = (reply.chart as { type?: string } | null)?.type === "line" ? "line" : "bar";
  const build = useCallback(
    (theme: ChartTheme) => buildOption(viz, data ?? { columns: [], rows: [] }, {}, locale, theme),
    [data, viz, locale],
  );
  if (!data) return null;
  return (
    <div className={s.chart}>
      <EChart build={build} height={240} label={t("agent.chart")} />
    </div>
  );
}

/** «Собрать отчёт в BI»: the answer becomes an ad hoc dashboard; the link opens it in BI. */
function ReportButton({ runId }: { runId: string }) {
  const { t } = useI18n();
  const toast = useToast();
  const build = useBuildReport();
  if (build.data)
    return (
      <Link to={build.data.url} className={s.reportLink}>
        <LayoutDashboard size={14} aria-hidden /> {t("agent.reportOpen", { n: build.data.widgets })}
      </Link>
    );
  return (
    <Button
      size="sm"
      icon={<LayoutDashboard size={14} />}
      loading={build.isPending}
      title={t("agent.reportHint")}
      onClick={() => build.mutate(runId, { onError: (e) => toast.error(e.message) })}
    >
      {build.isPending ? t("agent.reportBuilding") : t("agent.report")}
    </Button>
  );
}

function Reply({ turn, onOption, onRate }: { turn: Turn; onOption: (o: string) => void; onRate: (r: -1 | 1) => void }) {
  const { t, locale } = useI18n();
  const r = turn.reply!;
  const outcomeLabel = t(`agent.outcome.${r.outcome}` as TKey);
  return (
    <div className={clsx(s.answer, s[`o_${r.outcome}`])}>
      <div className={s.head}>
        {r.outcome === "answer" && <Database size={16} aria-hidden />}
        {r.outcome === "clarify" && <CircleHelp size={16} aria-hidden />}
        {r.outcome === "escalate" && <UserRoundCheck size={16} aria-hidden />}
        {r.outcome === "refuse" && <ShieldAlert size={16} aria-hidden />}
        <Badge tone={OUTCOME_TONE[r.outcome]}>{outcomeLabel}</Badge>
        {r.level && <Badge tone="violet">{t(`agent.level.${r.level}` as TKey)}</Badge>}
        {r.confidence != null && (
          <Badge tone={r.confidence >= 0.7 ? "pos" : "warn"} mono>
            {t("agent.confidence", { v: r.confidence.toFixed(2) })}
          </Badge>
        )}
        {r.degraded && (
          <Badge tone="warn" title={t("agent.degradedHint")}>
            {t("agent.degraded")}
          </Badge>
        )}
      </div>

      <Markdown>{r.text}</Markdown>

      {r.clarify.length > 0 && (
        <div className={s.options}>
          {r.clarify.flatMap((c) =>
            c.options.map((o) => (
              <button key={`${c.name}:${o}`} type="button" className={s.option} onClick={() => onOption(o)}>
                {o}
              </button>
            )),
          )}
        </div>
      )}

      {r.outcome === "answer" && <AnswerChart reply={r} />}

      {r.echo && <p className={s.echo}>{r.echo}</p>}

      <div className={s.why}>
        <strong>{t("agent.why")}</strong> {r.reason}
      </div>

      {r.rules.length > 0 && (
        <div className={s.rules}>
          {r.rules.map((rule) => (
            <span key={rule.code} className={s.rule} title={rule.title}>
              <b>{rule.code}</b> {rule.title}
            </span>
          ))}
        </div>
      )}

      {r.escalation && (
        <div className={s.escalation}>
          <UserRoundCheck size={14} aria-hidden /> {t("agent.escalated")}
        </div>
      )}

      {r.rows.length > 0 && (
        <details className={s.details}>
          <summary>{t("agent.table", { n: r.rows.length })}</summary>
          <ResultTable
            columns={r.columns.map((name) => ({
              name,
              type: typeof r.rows[0]?.[r.columns.indexOf(name)] === "number" ? "number" : "text",
            }))}
            rows={r.rows}
            locale={locale}
            maxHeight={280}
          />
        </details>
      )}
      {r.sql && (
        <details className={s.details}>
          <summary>SQL</summary>
          <pre className={s.sql}>{r.sql}</pre>
        </details>
      )}
      <details className={s.details}>
        <summary>{t("agent.trace", { n: r.trace.length, ms: Math.round(r.elapsed_ms) })}</summary>
        <ol className={s.trace}>
          {r.trace.map((st, i) => (
            <li key={i}>
              <Badge tone={STEP_TONE[st.status] ?? "neutral"} mono>
                {st.skill}
              </Badge>
              <span className={s.stepName}>{st.name}</span>
              <span className={s.stepDetail}>{st.detail}</span>
            </li>
          ))}
        </ol>
      </details>

      <div className={s.footer}>
        {r.outcome === "answer" && <ReportButton runId={r.run_id} />}
        {r.kb_item_id && (
          <Link to={`/kb/${r.kb_item_id}`} className={s.kb}>
            <BookOpen size={14} aria-hidden /> {t("agent.savedToKb")}
          </Link>
        )}
        <span style={{ flex: 1 }} />
        <IconButton
          size="sm"
          variant={turn.rating === 1 ? "primary" : "ghost"}
          label={t("ai.helpful")}
          onClick={() => onRate(1)}
        >
          <ThumbsUp size={14} />
        </IconButton>
        <IconButton
          size="sm"
          variant={turn.rating === -1 ? "primary" : "ghost"}
          label={t("ai.notHelpful")}
          onClick={() => onRate(-1)}
        >
          <ThumbsDown size={14} />
        </IconButton>
      </div>
    </div>
  );
}

export function AgentChat({
  compact = false,
  request,
}: {
  compact?: boolean;
  request?: { q: string; n: number } | null;
}) {
  const { t } = useI18n();
  const toast = useToast();
  const { project } = useProject();
  const status = useAgentStatus();
  const askM = useAgentAsk();
  const feedback = useAgentFeedback();
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [conversation, setConversation] = useState(newConversation);
  const bottom = useRef<HTMLDivElement>(null);
  const busy = turns.some((x) => x.loading);

  const update = (i: number, patch: Partial<Turn>) =>
    setTurns((all) => all.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  const ask = (q: string) => {
    const text = q.trim();
    if (!text || busy || !project) return;
    const i = turns.length;
    setTurns((all) => [...all, { question: text, loading: true }]);
    setQuestion("");
    askM.mutate(
      { project_id: project.id, question: text, conversation_id: conversation, channel: "web" },
      {
        onSuccess: (reply) => update(i, { reply, loading: false }),
        onError: (e) => update(i, { error: e.message, loading: false }),
      },
    );
  };

  const rate = (i: number, rating: -1 | 1) => {
    const id = turns[i].reply?.run_id;
    if (!id) return;
    feedback.mutate(
      { id, rating },
      {
        onSuccess: () => (update(i, { rating }), toast.success(t("ai.thanks"))),
        onError: (e) => toast.error(e.message),
      },
    );
  };

  const reset = () => {
    setTurns([]);
    setConversation(newConversation());
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    ask(question);
  };

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end", behavior: "smooth" });
  }, [turns.length, busy]);

  useEffect(() => {
    if (request) ask(request.q);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request?.n]);

  if (!project)
    return <EmptyState icon={<Bot size={28} />} title={t("agent.noProject")} description={t("agent.noProjectText")} />;

  return (
    <div className={clsx(s.wrap, compact && s.compact)}>
      <div className={s.modeRow}>
        <Bot size={16} aria-hidden />
        <span className="muted">
          {t("agent.project", { name: project.name })} ·{" "}
          {status.data?.mode === "full"
            ? t("agent.modeFull", { model: status.data.model ?? "" })
            : t("agent.modeRules")}
        </span>
        <span style={{ flex: 1 }} />
        {turns.length > 0 && (
          <Button size="sm" variant="ghost" icon={<RotateCcw size={14} />} onClick={reset}>
            {t("agent.newChat")}
          </Button>
        )}
      </div>

      {turns.length === 0 && (
        <Card title={t("ai.examples")}>
          <div className={s.examples}>
            {EXAMPLES.map((k) => (
              <button key={k} type="button" className={s.example} onClick={() => ask(t(k))}>
                <ChevronRight size={14} aria-hidden /> {t(k)}
              </button>
            ))}
          </div>
        </Card>
      )}

      {turns.map((turn, i) => (
        <div key={i} className={s.turn}>
          <div className={s.question}>{turn.question}</div>
          {turn.loading && (
            <div className={clsx(s.answer, s.loading)} aria-busy="true" aria-live="polite">
              <Spinner size={16} /> <span className="muted">{t("agent.working")}</span>
            </div>
          )}
          {turn.error && <ErrorBox>{turn.error}</ErrorBox>}
          {turn.reply && <Reply turn={turn} onOption={ask} onRate={(r) => rate(i, r)} />}
        </div>
      ))}
      <div ref={bottom} />

      <Card>
        <form className={s.composer} onSubmit={submit}>
          <Textarea
            rows={compact ? 2 : 3}
            aria-label={t("agent.ask")}
            placeholder={t("agent.placeholder")}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                ask(question);
              }
            }}
          />
          <div className={s.composerRow}>
            <span className="muted">{t("agent.hint")}</span>
            <Button variant="primary" type="submit" icon={<Send size={16} />} disabled={!question.trim() || busy}>
              {t("agent.ask")}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
