import type { ChartData } from "../../shared/charts/buildOption";
import type { AgentReply } from "./api";

const PCT = /retention|share|conversion|_rate|roas|доля/i;
const MONEY = /revenue|arpu|ltv|cpi|spend|usd|check|arppu|arpdau/i;

/** Agent spec {type, x, y[], series} → semantic-style chart data for the shared chart builder. */
export function chartData(reply: AgentReply): ChartData | null {
  const spec = reply.chart as { type?: string; x?: string; y?: string[]; series?: string | null } | null;
  if (!spec?.x || !spec.y?.length) return null;
  const pick = [spec.x, ...(spec.series ? [spec.series] : []), ...spec.y];
  const idx = pick.map((c) => reply.columns.indexOf(c));
  if (idx.some((i) => i < 0)) return null;
  const columns = pick.map((key, n) => ({
    key,
    name: key,
    role: n === 0 ? (spec.type === "line" ? "period" : "dimension") : n === 1 && spec.series ? "dimension" : "metric",
    format: PCT.test(key) ? "percent" : MONEY.test(key) ? "currency" : "number",
  }));
  return { columns, rows: reply.rows.map((r) => idx.map((i) => r[i])) };
}
