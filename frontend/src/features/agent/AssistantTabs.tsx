import { Bot, BookOpen, Gauge, UserRoundCheck } from "lucide-react";
import { useState } from "react";
import { useI18n } from "../../shared/i18n";
import { Tabs } from "../../shared/ui";
import { useCan } from "../auth/AuthProvider";
import { AssistantChat } from "../ai/AssistantChat";
import { useProject } from "../projects/ProjectProvider";
import { AgentChat } from "./AgentChat";
import s from "./agent.module.css";
import { EscalationsPanel } from "./EscalationsPanel";
import { QualityPanel } from "./QualityPanel";

export type AssistantTab = "agent" | "kb" | "queue" | "quality";

/** One assistant entry point: the data agent (default), knowledge-base answers and, for analysts, escalations. */
export function AssistantTabs({
  compact = false,
  request,
  initial = "agent",
  selectedRun,
}: {
  compact?: boolean;
  request?: { q: string; n: number } | null;
  initial?: AssistantTab;
  selectedRun?: string | null;
}) {
  const { t } = useI18n();
  const can = useCan();
  const { project } = useProject();
  const [tab, setTab] = useState<AssistantTab>(initial);
  const analyst = can("ai:sql", project?.id);
  const items = [
    { key: "agent" as const, label: t("agent.tabAgent"), icon: <Bot size={15} /> },
    { key: "kb" as const, label: t("agent.tabKb"), icon: <BookOpen size={15} /> },
    ...(analyst && !compact
      ? [
          { key: "queue" as const, label: t("agent.tabQueue"), icon: <UserRoundCheck size={15} /> },
          { key: "quality" as const, label: t("agent.tabQuality"), icon: <Gauge size={15} /> },
        ]
      : []),
  ];
  return (
    <div className={compact ? s.tabsWrapCompact : s.tabsWrap}>
      <Tabs items={items} value={tab} onChange={(k) => setTab(k as AssistantTab)} variant="pills" />
      {/* both chats stay mounted so switching tabs keeps the conversation */}
      <div hidden={tab !== "agent"}>
        <AgentChat compact={compact} request={tab === "agent" ? request : null} />
      </div>
      <div hidden={tab !== "kb"}>
        <AssistantChat compact={compact} request={tab === "kb" ? request : null} />
      </div>
      {tab === "queue" && <EscalationsPanel selected={selectedRun} />}
      {tab === "quality" && <QualityPanel />}
    </div>
  );
}
