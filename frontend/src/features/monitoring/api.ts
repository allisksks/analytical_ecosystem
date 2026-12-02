import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../shared/api/client";
import type { Schemas } from "../../shared/api/types";

export type MonitoringRun = Schemas["MonitoringRunOut"];
export type Trend = Schemas["MonitoringTrendOut"];

/** A finding of a daily check (see backend monitoring/checks.py). */
export interface Finding {
  check: string;
  key: string;
  level: "yellow" | "red";
  title: string;
  segment: string;
  metric: string;
  day: string | null;
  value: number | null;
  baseline: number | null;
  deviation: number | null;
  detail: string;
  new: boolean;
}

export interface CheckResult {
  id: "ua_cohorts" | "data_flow" | "matchmaking";
  title: string;
  cadence: string;
  rules: string[];
  status: "ok" | "yellow" | "red" | "no_data";
  findings: Finding[];
  measured: Record<string, unknown>[];
  notes: string[];
  error: string;
}

/** One row of the signal contract (see backend monitoring/signals.py). */
export interface Signal {
  metric: string;
  label: string;
  layer: "" | "mechanic" | "experience" | "outcome";
  week: string | null;
  fact: number | null;
  norm: number | null;
  low: number | null;
  high: number | null;
  deviation: number | null;
  delta: number | null;
  cumulative: number;
  since: string | null;
  weeks_outside: number;
  direction: "" | "up" | "down";
  bad: boolean;
  status: "ok" | "watch" | "red" | "no_data";
  segments: { dimension: string; value: string; fact: number; norm: number; deviation: number; status: string }[];
  segments_consistent: boolean | null;
  chain: string[];
  series: { week: string; value: number }[];
  trend_id: string | null;
  trend_status: string | null;
  suppressed: boolean;
}

const key = (projectId: string | null | undefined) => ["monitoring", projectId];

export const useLatestRun = (projectId: string | null | undefined) =>
  useQuery({
    queryKey: [...key(projectId), "latest"],
    enabled: !!projectId,
    queryFn: async () =>
      (await api.GET("/api/v1/monitoring/latest", { params: { query: { project_id: projectId! } } })).data ?? null,
  });

export const useRunMonitoring = (projectId: string | null | undefined) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      (await api.POST("/api/v1/monitoring/run", { params: { query: { project_id: projectId! } } })).data!,
    onSuccess: () => qc.invalidateQueries({ queryKey: key(projectId) }),
  });
};

export const useDecideTrend = (projectId: string | null | undefined) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: Schemas["MonitoringDecisionIn"] }) =>
      (await api.POST("/api/v1/monitoring/trends/{trend_id}", { params: { path: { trend_id: id } }, body })).data!,
    onSuccess: () => qc.invalidateQueries({ queryKey: key(projectId) }),
  });
};
