import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../shared/api/client";
import type { Schemas } from "../../shared/api/types";

export type AgentReply = Schemas["AgentReplyOut"];
export type AgentRun = Schemas["AgentRunDetailOut"];
export type AgentStep = Schemas["AgentStepOut"];

export const useAgentStatus = () =>
  useQuery({
    queryKey: ["agent", "status"],
    queryFn: async () => (await api.GET("/api/v1/agent/status")).data!,
    staleTime: 60_000,
  });

export const useAgentAsk = () =>
  useMutation({
    mutationFn: async (body: Schemas["AgentAskIn"]) => (await api.POST("/api/v1/agent/ask", { body })).data!,
  });

export const useAgentFeedback = () =>
  useMutation({
    mutationFn: async ({ id, rating, comment = "" }: { id: string; rating: -1 | 0 | 1; comment?: string }) =>
      (
        await api.POST("/api/v1/agent/runs/{run_id}/feedback", {
          params: { path: { run_id: id } },
          body: { rating, comment },
        })
      ).data!,
  });

/** D2: turns an answer into an ad hoc BI dashboard (answer, cuts, related metrics from the metric map). */
export const useBuildReport = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (runId: string) =>
      (await api.POST("/api/v1/agent/runs/{run_id}/report", { params: { path: { run_id: runId } } })).data!,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dashboards"] }),
  });
};

export const useMetricMap = (projectId: string | null | undefined) =>
  useQuery({
    queryKey: ["agent", "metric-map", projectId],
    enabled: !!projectId,
    queryFn: async () =>
      (await api.GET("/api/v1/agent/metric-map", { params: { query: { project_id: projectId! } } })).data!,
  });

export const useMetricMapCatalog = (projectId: string | null | undefined) =>
  useQuery({
    queryKey: ["agent", "metric-map-catalog", projectId],
    enabled: !!projectId,
    staleTime: 300_000,
    queryFn: async () =>
      (await api.GET("/api/v1/agent/metric-map/catalog", { params: { query: { project_id: projectId! } } })).data!,
  });

export const useSaveMetricMap = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ projectId, body }: { projectId: string; body: Schemas["MetricMapIn"] }) =>
      (await api.PUT("/api/v1/agent/metric-map", { params: { query: { project_id: projectId } }, body })).data!,
    onSuccess: (_d, v) => qc.invalidateQueries({ queryKey: ["agent", "metric-map", v.projectId] }),
  });
};

export const useAgentRun = (id: string | null) =>
  useQuery({
    queryKey: ["agent", "run", id],
    enabled: !!id,
    queryFn: async () => (await api.GET("/api/v1/agent/runs/{run_id}", { params: { path: { run_id: id! } } })).data!,
  });

export const useEscalations = (projectId: string | null | undefined, enabled: boolean) =>
  useQuery({
    queryKey: ["agent", "escalations", projectId],
    enabled: !!projectId && enabled,
    queryFn: async () =>
      (await api.GET("/api/v1/agent/escalations", { params: { query: { project_id: projectId! } } })).data!,
  });

export const useResolveEscalation = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, status, comment = "" }: { id: string; status: "taken" | "resolved"; comment?: string }) =>
      (
        await api.POST("/api/v1/agent/escalations/{run_id}", {
          params: { path: { run_id: id } },
          body: { status, comment },
        })
      ).data!,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["agent", "escalations"] });
      void qc.invalidateQueries({ queryKey: ["inbox"] });
    },
  });
};

export const useInsights = (projectId: string | null | undefined, enabled: boolean) =>
  useQuery({
    queryKey: ["agent", "insights", projectId],
    enabled: !!projectId && enabled,
    queryFn: async () =>
      (await api.GET("/api/v1/agent/insights", { params: { query: { project_id: projectId!, days: 30 } } }))
        .data as unknown as Insights,
  });

export interface Insights {
  total: number;
  outcomes: Record<string, number>;
  autonomy: number | null;
  levels: Record<string, number>;
  top_rules: [string, number][];
  top_escalation_reasons: [string, number][];
  degraded_share: number | null;
  satisfaction: number | null;
  avg_elapsed_ms: number | null;
}

export interface QualityMetric {
  key: string;
  name: string;
  unit: "s" | "pct";
  direction: "lower" | "higher";
  target: number;
  warn: number;
  as_is: string;
  measures: string;
  why: string;
  formula: string;
  source: string;
  better: string;
  value: number | null;
  previous: number | null;
  delta: number | null;
  improved: boolean | null;
  n: number;
  status: "ok" | "warn" | "bad" | "low" | "nodata";
}

export interface QualityFailure {
  run_id: string;
  at: string;
  question: string;
  stage: string;
  stage_name: string;
  cause: string;
  outcome: string;
  needs_human: boolean;
}

export interface QualityDay {
  date: string;
  total: number;
  answer: number;
  clarify: number;
  escalate: number;
  refuse: number;
  failed: number;
  p90: number | null;
}

export interface Quality {
  window: { days: number; from: string; to: string; previous_from: string };
  freshness: { last_run_at: string | null; hours_since_last_run: number | null; source: string; demo_runs: number };
  total: number;
  previous_total: number;
  outcomes: Record<string, number>;
  levels: Record<string, number>;
  metrics: QualityMetric[];
  series: QualityDay[];
  failures: QualityFailure[];
  failure_total: number;
  failures_by_stage: { stage: string; count: number }[];
  recurring_failures: { signature: string; count: number; since: string }[];
  needs_human: {
    open_escalations: number;
    overdue: number;
    failures_waiting: number;
    items: { run_id: string; question: string; reason: string; status: string; age_hours: number; overdue: boolean }[];
  };
  top_rules: [string, number][];
  top_reasons: [string, number][];
  consistency: { journal_runs: number; sum_of_outcomes: number };
}

export const useQuality = (projectId: string | null | undefined, days: number, enabled: boolean) =>
  useQuery({
    queryKey: ["agent", "quality", projectId, days],
    enabled: !!projectId && enabled,
    refetchInterval: 60_000,
    queryFn: async () => {
      const r = await api.GET(
        "/api/v1/agent/quality" as never,
        {
          params: { query: { project_id: projectId!, days } },
        } as never,
      );
      return (r as { data: unknown }).data as Quality;
    },
  });
