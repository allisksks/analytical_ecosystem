import clsx from "clsx";
import { BellOff, Info } from "lucide-react";
import { useI18n, type TKey } from "../../shared/i18n";
import { Badge, Card, ErrorBox, Table, type Tone } from "../../shared/ui";
import type { CheckResult, Finding } from "./api";
import s from "./monitoring.module.css";

const LEVEL_TONE: Record<string, Tone> = { red: "neg", yellow: "warn", ok: "pos", no_data: "neutral" };
const COLS = [
  "platform",
  "level",
  "checked",
  "small",
  "flagged",
  "stream",
  "fact",
  "norm",
  "hours_checked",
  "holes",
  "region",
  "queue",
  "players",
  "emptiest_hour",
] as const;

function cell(v: unknown): string {
  if (v == null) return "—";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : v.toFixed(1);
  return String(v);
}

function FindingRow({ f }: { f: Finding }) {
  const { t } = useI18n();
  return (
    <div className={clsx(s.card, f.level === "red" && s.cardBad)}>
      <div className={s.cardHead}>
        <Badge tone={LEVEL_TONE[f.level]}>{t(`monitoring.level.${f.level}` as TKey)}</Badge>
        <strong>{f.title}</strong>
        <span style={{ flex: 1 }} />
        <Badge tone={f.new ? "info" : "neutral"}>{f.new ? t("monitoring.new") : t("monitoring.ongoing")}</Badge>
      </div>
      {f.detail && <div className="muted">{f.detail}</div>}
      {f.day && <div className="muted">{t("monitoring.forDay", { day: f.day })}</div>}
    </div>
  );
}

/** One daily check: the rules it follows, what it looked at, and its findings. Silence is credible because
 *  «what was measured» is always shown. */
export function ChecksView({ check }: { check: CheckResult }) {
  const { t } = useI18n();
  const cols = COLS.filter((c) => check.measured.some((m) => c in m));
  return (
    <div className={s.list}>
      <div className={s.summary}>
        <Badge tone={LEVEL_TONE[check.status]}>{t(`monitoring.checkStatus.${check.status}` as TKey)}</Badge>
        <span className="muted">{check.cadence}</span>
      </div>

      {check.error && <ErrorBox>{check.error}</ErrorBox>}

      {check.status === "ok" && (
        <div className={s.quiet}>
          <BellOff size={18} aria-hidden /> {t("monitoring.quiet")}
        </div>
      )}
      {check.findings.length > 0 && (
        <Card title={t("monitoring.findings", { n: check.findings.length })}>
          <div className={s.list}>
            {check.findings.map((f) => (
              <FindingRow key={f.key} f={f} />
            ))}
          </div>
        </Card>
      )}

      {check.notes.length > 0 && (
        <div className={s.notes}>
          {check.notes.map((n) => (
            <div key={n}>
              <Info size={14} aria-hidden /> {n}
            </div>
          ))}
        </div>
      )}

      <details className={s.rules}>
        <summary>{t("monitoring.rules")}</summary>
        <ul>
          {check.rules.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      </details>

      {check.measured.length > 0 && (
        <details className={s.rules}>
          <summary>{t("monitoring.measured", { n: check.measured.length })}</summary>
          <Table compact>
            <thead>
              <tr>
                {cols.map((c) => (
                  <th key={c}>{t(`monitoring.cols.${c}` as TKey)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {check.measured.map((m, i) => (
                <tr key={i}>
                  {cols.map((c) => (
                    <td key={c}>{cell(m[c])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </Table>
        </details>
      )}
    </div>
  );
}
