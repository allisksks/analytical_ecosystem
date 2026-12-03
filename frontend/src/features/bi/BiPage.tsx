import { BarChart3, Bot, Check, Folder, LayoutTemplate, Pencil, Plus, Share2, Trash2 } from "lucide-react";
import clsx from "clsx";
import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import { useParams, useSearchParams } from "react-router";
import type { Dashboard, DashboardSummary, WidgetOut } from "../../shared/api/types";
import { PageBody } from "../../layout/AppShell";
import { useI18n, type TKey } from "../../shared/i18n";
import { Badge, Button, Card, EmptyState, MenuItem, PageHeader, PageSpinner, Popover, Select } from "../../shared/ui";
import { useCan } from "../auth/AuthProvider";
import { useProject } from "../projects/ProjectProvider";
import { BlockEditor } from "./BlockEditor";
import { CohortsPage } from "./CohortsPage";
import { DashboardGrid } from "./DashboardGrid";
import { FilterBar, type FilterState } from "./FilterBar";
import { ShareDialog } from "./ShareDialog";
import { useBiMutations, useDashboard, useDashboards, useTemplates } from "./api";
import { defaultFilters, toGlobal } from "./filters";
import s from "./bi.module.css";

type Section = "dashboards" | "portfolio" | "cohorts";
const FOLDERS = ["periodic", "cohort", "monetisation", "version_comparison", "monitoring", "adhoc", ""] as const;
type FolderKey = (typeof FOLDERS)[number];

/** Dashboards grouped by folder; the «Ad hoc» folder holds reports built by the AI agent. */
function FolderNav({
  items,
  selected,
  onSelect,
}: {
  items: DashboardSummary[];
  selected: string | undefined;
  onSelect: (id: string) => void;
}) {
  const { t } = useI18n();
  const groups = FOLDERS.map((f) => ({ f, items: items.filter((d) => (d.folder ?? "") === f) })).filter(
    (g) => g.items.length > 0,
  );
  return (
    <nav className={s.folders} aria-label={t("bi.folders.title")}>
      {groups.map((g) => (
        <section key={g.f || "general"} className={s.folder}>
          <h3 className={s.folderTitle}>
            {g.f === "adhoc" ? <Bot size={14} aria-hidden /> : <Folder size={14} aria-hidden />}
            {t(`bi.folders.${g.f || "general"}` as TKey)}
            <span className={s.folderCount}>{g.items.length}</span>
          </h3>
          {g.items.map((d) => (
            <button
              key={d.id}
              type="button"
              className={clsx(s.folderItem, d.id === selected && s.folderItemActive)}
              aria-current={d.id === selected ? "page" : undefined}
              onClick={() => onSelect(d.id)}
              title={d.description || d.title}
            >
              {d.title}
            </button>
          ))}
        </section>
      ))}
    </nav>
  );
}

export function BiPage() {
  const { section = "dashboards" } = useParams<{ section?: Section }>();
  return (
    <PageBody wide>
      {section === "cohorts" ? <CohortsPage /> : <Dashboards portfolio={section === "portfolio"} />}
    </PageBody>
  );
}

function Dashboards({ portfolio }: { portfolio: boolean }) {
  const { t } = useI18n();
  const can = useCan();
  const { project } = useProject();
  const projectId = portfolio ? null : (project?.id ?? null);
  const list = useDashboards(projectId, portfolio);
  const templates = useTemplates();
  const m = useBiMutations();
  const [params, setParams] = useSearchParams();
  const selectedId = params.get("d") ?? list.data?.[0]?.id;
  const dash = useDashboard(selectedId);
  const canCreate = portfolio
    ? can("dashboards:edit") && can("portfolio:view")
    : can("dashboards:edit", projectId) || can("dashboards:edit_own", projectId);
  const scopeTemplates = (templates.data ?? []).filter((tp) => (tp.scope === "portfolio") === portfolio);
  const select = (id: string) => setParams({ d: id });

  if (list.isPending) return <PageSpinner />;

  const createMenu = canCreate && (
    <Popover
      align="end"
      trigger={({ toggle }) => (
        <Button variant="primary" icon={<Plus size={16} />} onClick={toggle}>
          {t("bi.newDashboard")}
        </Button>
      )}
    >
      {(close) => (
        <>
          <MenuItem
            icon={<BarChart3 size={16} />}
            onClick={() => {
              close();
              m.create.mutate(
                { project_id: projectId, title: t("bi.newDashboard"), description: "", filters: { period_days: 30 } },
                {
                  onSuccess: (d) => {
                    select(d.id);
                  },
                },
              );
            }}
          >
            {t("bi.newDashboard")}
          </MenuItem>
          {scopeTemplates.map((tp) => (
            <MenuItem
              key={tp.key}
              icon={<LayoutTemplate size={16} />}
              onClick={() => {
                close();
                m.fromTemplate.mutate(
                  { project_id: projectId, template_key: tp.key },
                  { onSuccess: (d) => select(d.id) },
                );
              }}
            >
              {t("bi.fromTemplate")}: {tp.title}
            </MenuItem>
          ))}
        </>
      )}
    </Popover>
  );

  if (!list.data?.length) {
    return (
      <Card>
        <EmptyState
          icon={<BarChart3 size={26} />}
          title={t("bi.noDashboards")}
          description={t("bi.noDashboardsHint")}
          action={createMenu}
        />
      </Card>
    );
  }

  return (
    <div className={s.withFolders}>
      <FolderNav items={list.data} selected={selectedId} onSelect={select} />
      <div className={s.folderMain}>
        {dash.isPending ? (
          <PageSpinner />
        ) : dash.data ? (
          <DashboardView
            key={dash.data.id}
            dashboard={dash.data}
            projectId={projectId}
            crumbs={["BI", portfolio ? t("bi.portfolio") : (project?.name ?? "")]}
            portfolio={portfolio}
            createMenu={createMenu}
            onDeleted={() => setParams({})}
          />
        ) : null}
      </div>
    </div>
  );
}

function DashboardView({
  dashboard,
  projectId,
  crumbs,
  portfolio,
  createMenu,
  onDeleted,
}: {
  dashboard: Dashboard;
  projectId: string | null;
  crumbs: string[];
  portfolio: boolean;
  createMenu: ReactNode;
  onDeleted: () => void;
}) {
  const { t } = useI18n();
  const m = useBiMutations();
  const [editing, setEditing] = useState(false);
  const [block, setBlock] = useState<WidgetOut | "new" | null>(null);
  const [sharing, setSharing] = useState(false);
  const [filters, setFilters] = useState<FilterState>(() =>
    defaultFilters(Number(dashboard.filters?.period_days ?? 30)),
  );
  const global = useMemo(() => toGlobal(filters), [filters]);
  return (
    <>
      <PageHeader
        crumbs={[...crumbs, t(`bi.folders.${dashboard.folder || "general"}` as TKey)]}
        title={
          <>
            {dashboard.title}{" "}
            {dashboard.folder === "adhoc" && (
              <Badge tone="violet">
                <Bot size={12} aria-hidden /> {t("bi.folders.byAgent")}
              </Badge>
            )}
          </>
        }
        subtitle={
          dashboard.description ? <span className={s.dashDescription}>{dashboard.description}</span> : undefined
        }
        actions={
          <>
            {dashboard.can_edit && (
              <>
                <Button icon={<Share2 size={16} />} onClick={() => setSharing(true)}>
                  {t("bi.share")}
                </Button>
                {editing && (
                  <>
                    <Select
                      aria-label={t("bi.folders.move")}
                      value={dashboard.folder ?? ""}
                      onChange={(e) =>
                        m.update.mutate({ id: dashboard.id, body: { folder: e.target.value as FolderKey } })
                      }
                    >
                      {FOLDERS.map((f) => (
                        <option key={f || "general"} value={f}>
                          {t(`bi.folders.${f || "general"}` as TKey)}
                        </option>
                      ))}
                    </Select>
                    <Button
                      icon={<Trash2 size={16} />}
                      variant="ghost"
                      onClick={() => {
                        if (window.confirm(t("bi.deleteDashboardConfirm")))
                          m.remove.mutate(dashboard.id, { onSuccess: onDeleted });
                      }}
                    >
                      {t("common.delete")}
                    </Button>
                    <Button icon={<Plus size={16} />} onClick={() => setBlock("new")}>
                      {t("bi.addBlock")}
                    </Button>
                  </>
                )}
                <Button
                  variant={editing ? "primary" : "secondary"}
                  icon={editing ? <Check size={16} /> : <Pencil size={16} />}
                  onClick={() => setEditing((v) => !v)}
                >
                  {editing ? t("bi.done") : t("bi.edit")}
                </Button>
              </>
            )}
            {createMenu}
          </>
        }
      />
      <FilterBar
        value={filters}
        onChange={setFilters}
        projectId={projectId}
        dimensionKeys={portfolio ? ["app_id"] : ["platform", "country", "source"]}
      />
      <DashboardGrid dashboard={dashboard} filters={global} editing={editing} onConfigure={(w) => setBlock(w)} />
      {block && (
        <BlockEditor
          dashId={dashboard.id}
          projectId={projectId}
          widget={block === "new" ? null : block}
          filters={global}
          onClose={() => setBlock(null)}
        />
      )}
      {sharing && <ShareDialog dashboard={dashboard} onClose={() => setSharing(false)} />}
    </>
  );
}
