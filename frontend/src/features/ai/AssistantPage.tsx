import { useSearchParams } from "react-router";
import { PageBody } from "../../layout/AppShell";
import { useI18n } from "../../shared/i18n";
import { PageHeader } from "../../shared/ui";
import { AssistantTabs } from "../agent/AssistantTabs";
import s from "./ai.module.css";

export function AssistantPage() {
  const { t } = useI18n();
  const [params] = useSearchParams();
  const run = params.get("run");
  return (
    <PageBody>
      <div className={s.pageWrap}>
        <PageHeader title={t("ai.title")} subtitle={t("agent.subtitle")} />
        <AssistantTabs
          request={params.get("q") ? { q: params.get("q")!, n: 1 } : null}
          initial={run ? "queue" : "agent"}
          selectedRun={run}
        />
      </div>
    </PageBody>
  );
}
