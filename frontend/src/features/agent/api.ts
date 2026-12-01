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
