import { describe, expect, it } from "vitest";
import type { AgentReply } from "./api";
import { chartData } from "./chart";

const reply = (over: Partial<AgentReply>): AgentReply =>
  ({ columns: [], rows: [], chart: null, ...over }) as unknown as AgentReply;

describe("chartData", () => {
  it("maps a time series to period + metric with percent format", () => {
    const d = chartData(
      reply({
        columns: ["install_date", "installs", "retention"],
        rows: [
          ["2026-11-01", 100, 0.2],
          ["2026-11-02", 120, 0.25],
        ],
        chart: { type: "line", x: "install_date", y: ["retention"], series: null },
      }),
    );
    expect(d?.columns.map((c) => [c.key, c.role, c.format])).toEqual([
      ["install_date", "period", "number"],
      ["retention", "metric", "percent"],
    ]);
    expect(d?.rows).toEqual([
      ["2026-11-01", 0.2],
      ["2026-11-02", 0.25],
    ]);
  });

  it("returns null without a chart spec or with unknown columns", () => {
    expect(chartData(reply({}))).toBeNull();
    expect(chartData(reply({ columns: ["a"], chart: { type: "bar", x: "a", y: ["b"] } }))).toBeNull();
  });
});
