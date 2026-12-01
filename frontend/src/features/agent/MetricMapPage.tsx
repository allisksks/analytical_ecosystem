import {
  addEdge,
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { FlaskConical, Lightbulb, Save, Sigma, StickyNote, Trash2, Zap } from "lucide-react";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { PageBody } from "../../layout/AppShell";
import type { Schemas } from "../../shared/api/types";
import { useI18n, type TKey } from "../../shared/i18n";
import {
  Badge,
  Button,
  Card,
  Field,
  Input,
  PageHeader,
  PageSpinner,
  Select,
  Textarea,
  useToast,
} from "../../shared/ui";
import { useProject } from "../projects/ProjectProvider";
import { useMetricMap, useMetricMapCatalog, useSaveMetricMap } from "./api";
import s from "./metricMap.module.css";

type Kind = Schemas["MapNode"]["kind"];
type Relation = Schemas["MapEdge"]["relation"];
type Sign = Schemas["MapEdge"]["sign"];
type Layer = Schemas["MapNode"]["layer"];
type NodeData = { kind: Kind; ref: string; label: string; note: string; layer: Layer };
type EdgeData = { relation: Relation; sign: Sign; note: string };

const ICON: Record<Kind, ReactNode> = {
  metric: <Sigma size={14} />,
  event: <Zap size={14} />,
  feature: <FlaskConical size={14} />,
  hypothesis: <Lightbulb size={14} />,
  note: <StickyNote size={14} />,
};
const SHORT: Record<Relation, string> = {
  drives: "влияет",
  part_of: "входит в",
  leading: "ведущий",
  measures: "измеряет",
  correlates: "связано",
};

function MapNodeView({ data, selected }: NodeProps<Node<NodeData>>) {
  return (
    <div className={`${s.node} ${s[data.kind]} ${selected ? s.selected : ""}`} title={data.note || undefined}>
      <Handle type="target" position={Position.Top} className={s.handle} />
      <span className={s.nodeIcon}>{ICON[data.kind]}</span>
      <span className={s.nodeLabel}>{data.label || data.ref}</span>
      {data.layer && <span className={`${s.layerTag} ${s[`layer_${data.layer}`]}`}>{LAYER_SHORT[data.layer]}</span>}
      {data.note && <span className={s.nodeDot} aria-hidden />}
      <Handle type="source" position={Position.Bottom} className={s.handle} />
    </div>
  );
}

const LAYER_SHORT: Record<string, string> = { mechanic: "М", experience: "О", outcome: "И" };

const nodeTypes = { map: MapNodeView };

function edgeView(e: Edge<EdgeData>): Edge<EdgeData> {
  const d = e.data!;
  return {
    ...e,
    label: `${SHORT[d.relation]} ${d.sign}`,
    animated: false,
    style: { strokeDasharray: d.relation === "correlates" ? "6 4" : undefined, strokeWidth: 1.6 },
    markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
    className: d.sign === "-" ? s.edgeMinus : d.sign === "+" ? s.edgePlus : s.edgeUnknown,
  };
}

let seq = 0;
const newId = (prefix: string) => `${prefix}_${Date.now().toString(36)}_${seq++}`;

type MapDoc = Schemas["MetricMapOut"];

function toNodes(doc: MapDoc): Node<NodeData>[] {
  return doc.nodes.map((n) => ({
    id: n.id,
    type: "map",
    position: { x: n.x ?? 0, y: n.y ?? 0 },
    data: { kind: n.kind, ref: n.ref ?? "", label: n.label ?? "", note: n.note ?? "", layer: n.layer ?? "" },
  }));
}

function toEdges(doc: MapDoc): Edge<EdgeData>[] {
  return doc.edges.map((e) =>
    edgeView({
      id: e.id || newId("e"),
      source: e.source,
      target: e.target,
      data: { relation: e.relation ?? "drives", sign: e.sign ?? "?", note: e.note ?? "" },
    }),
  );
}

export function MetricMapPage() {
  const { project } = useProject();
  const map = useMetricMap(project?.id);
  if (map.isPending || !map.data || !project) return <PageSpinner />;
  // remounted on every saved version, so the editor always starts from what the server has
  return <MapEditor key={`${project.id}:${map.data.version}`} doc={map.data} projectId={project.id} />;
}

function MapEditor({ doc, projectId }: { doc: MapDoc; projectId: string }) {
  const { t } = useI18n();
  const toast = useToast();
  const catalog = useMetricMapCatalog(projectId);
  const save = useSaveMetricMap();
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<NodeData>>(toNodes(doc));
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge<EdgeData>>(toEdges(doc));
  const [dirty, setDirty] = useState(false);
  const canEdit = !!doc.can_edit;
  const map = { data: doc };

  const selectedNode = nodes.find((n) => n.selected);
  const selectedEdge = edges.find((e) => e.selected);

  const onConnect = useCallback(
    (c: Connection) => {
      setEdges((all) =>
        addEdge(
          edgeView({ ...c, id: newId("e"), data: { relation: "drives", sign: "?", note: "" } } as Edge<EdgeData>),
          all,
        ),
      );
      setDirty(true);
    },
    [setEdges],
  );

  const addNode = (kind: Kind, ref = "", label = "") => {
    const id = newId(kind);
    const count = nodes.length;
    setNodes((all) => [
      ...all.map((n) => ({ ...n, selected: false })),
      {
        id,
        type: "map",
        selected: true,
        position: { x: 80 + (count % 6) * 40, y: 80 + (count % 6) * 30 },
        data: {
          kind,
          ref,
          label: label || t(`metricMap.kinds.${kind}` as TKey),
          note: "",
          layer: kind === "event" || kind === "feature" ? "mechanic" : "",
        },
      },
    ]);
    setDirty(true);
  };

  const patchNode = (patch: Partial<NodeData>) => {
    if (!selectedNode) return;
    setNodes((all) => all.map((n) => (n.id === selectedNode.id ? { ...n, data: { ...n.data, ...patch } } : n)));
    setDirty(true);
  };
  const patchEdge = (patch: Partial<EdgeData>) => {
    if (!selectedEdge) return;
    setEdges((all) =>
      all.map((e) => (e.id === selectedEdge.id ? edgeView({ ...e, data: { ...e.data!, ...patch } }) : e)),
    );
    setDirty(true);
  };
  const removeSelected = () => {
    const ids = new Set(nodes.filter((n) => n.selected).map((n) => n.id));
    setNodes((all) => all.filter((n) => !n.selected));
    setEdges((all) => all.filter((e) => !e.selected && !ids.has(e.source) && !ids.has(e.target)));
    setDirty(true);
  };

  const onSave = () => {
    const body: Schemas["MetricMapIn"] = {
      nodes: nodes.map((n) => ({
        id: n.id,
        kind: n.data.kind,
        ref: n.data.ref,
        label: n.data.label,
        note: n.data.note,
        layer: n.data.layer,
        x: Math.round(n.position.x),
        y: Math.round(n.position.y),
      })),
      edges: edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        relation: e.data!.relation,
        sign: e.data!.sign,
        note: e.data!.note,
      })),
    };
    save.mutate(
      { projectId, body },
      {
        onSuccess: () => (setDirty(false), toast.success(t("metricMap.saved"))),
        onError: (e) => toast.error(e.message),
      },
    );
  };

  const usedMetrics = useMemo(
    () => new Set(nodes.filter((n) => n.data.kind === "metric").map((n) => n.data.ref)),
    [nodes],
  );
  const usedEvents = useMemo(
    () => new Set(nodes.filter((n) => n.data.kind === "event").map((n) => n.data.ref)),
    [nodes],
  );

  return (
    <PageBody wide>
      <PageHeader
        title={t("metricMap.title")}
        subtitle={t("metricMap.subtitle")}
        actions={
          canEdit && (
            <Button
              variant="primary"
              icon={<Save size={16} />}
              disabled={!dirty}
              loading={save.isPending}
              onClick={onSave}
            >
              {t("metricMap.save")}
            </Button>
          )
        }
      />
      <div className={s.status}>
        {!canEdit && <Badge tone="info">{t("metricMap.readOnly")}</Badge>}
        {map.data?.is_default && <Badge tone="warn">{t("metricMap.isDefault")}</Badge>}
        {!map.data?.is_default && map.data?.version ? (
          <span className="muted">{t("metricMap.version", { v: map.data.version, who: map.data.updated_by })}</span>
        ) : null}
        <span className="muted">{t("metricMap.legend")}</span>
      </div>

      {canEdit && (
        <div className={s.toolbar}>
          <Select
            aria-label={t("metricMap.addMetric")}
            value=""
            onChange={(e) => {
              const m = catalog.data?.metrics.find((x) => x.ref === e.target.value);
              if (m) addNode("metric", m.ref, m.label);
            }}
          >
            <option value="">+ {t("metricMap.addMetric")}…</option>
            {catalog.data?.metrics
              .filter((m) => !usedMetrics.has(m.ref))
              .map((m) => (
                <option key={m.ref} value={m.ref}>
                  {m.label} ({m.ref})
                </option>
              ))}
          </Select>
          <Select
            aria-label={t("metricMap.addEvent")}
            value=""
            onChange={(e) => e.target.value && addNode("event", e.target.value, e.target.value)}
          >
            <option value="">+ {t("metricMap.addEvent")}…</option>
            {catalog.data?.events
              .filter((x) => !usedEvents.has(x.ref))
              .map((x) => (
                <option key={x.ref} value={x.ref}>
                  {x.label}
                </option>
              ))}
          </Select>
          <Button size="sm" icon={<FlaskConical size={14} />} onClick={() => addNode("feature")}>
            {t("metricMap.addFeature")}
          </Button>
          <Button size="sm" icon={<Lightbulb size={14} />} onClick={() => addNode("hypothesis")}>
            {t("metricMap.addHypothesis")}
          </Button>
          <Button size="sm" icon={<StickyNote size={14} />} onClick={() => addNode("note")}>
            {t("metricMap.addNote")}
          </Button>
          <span className={s.hint}>{t("metricMap.hintConnect")}</span>
        </div>
      )}

      <div className={s.layout}>
        <div className={s.canvas}>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={(c) => {
              onNodesChange(c);
              if (c.some((x) => x.type === "position" || x.type === "remove")) setDirty(true);
            }}
            onEdgesChange={(c) => {
              onEdgesChange(c);
              if (c.some((x) => x.type === "remove")) setDirty(true);
            }}
            onConnect={canEdit ? onConnect : undefined}
            nodesDraggable={canEdit}
            nodesConnectable={canEdit}
            elementsSelectable
            deleteKeyCode={canEdit ? ["Delete", "Backspace"] : null}
            fitView
            fitViewOptions={{ padding: 0.04 }}
            minZoom={0.2}
            proOptions={{ hideAttribution: true }}
          >
            <Background gap={24} />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>

        <Card className={s.inspector}>
          {selectedNode ? (
            <>
              <div className={s.inspectorHead}>
                {ICON[selectedNode.data.kind]} {t(`metricMap.kinds.${selectedNode.data.kind}` as TKey)}
                {selectedNode.data.ref && <code>{selectedNode.data.ref}</code>}
              </div>
              <Field label={t("metricMap.label")}>
                <Input
                  value={selectedNode.data.label}
                  disabled={!canEdit}
                  onChange={(e) => patchNode({ label: e.target.value })}
                />
              </Field>
              <Field label={t("metricMap.layer")}>
                <Select
                  value={selectedNode.data.layer ?? ""}
                  disabled={!canEdit}
                  onChange={(e) => patchNode({ layer: e.target.value as Layer })}
                >
                  <option value="">{t("metricMap.layers.none")}</option>
                  <option value="mechanic">{t("metricMap.layers.mechanic")}</option>
                  <option value="experience">{t("metricMap.layers.experience")}</option>
                  <option value="outcome">{t("metricMap.layers.outcome")}</option>
                </Select>
              </Field>
              <Field label={t("metricMap.note")}>
                <Textarea
                  rows={5}
                  value={selectedNode.data.note}
                  disabled={!canEdit}
                  onChange={(e) => patchNode({ note: e.target.value })}
                />
              </Field>
            </>
          ) : selectedEdge ? (
            <>
              <div className={s.inspectorHead}>
                {nodes.find((n) => n.id === selectedEdge.source)?.data.label} →{" "}
                {nodes.find((n) => n.id === selectedEdge.target)?.data.label}
              </div>
              <Field label={t("metricMap.relation")}>
                <Select
                  value={selectedEdge.data!.relation}
                  disabled={!canEdit}
                  onChange={(e) => patchEdge({ relation: e.target.value as Relation })}
                >
                  {Object.entries(catalog.data?.relations ?? {}).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label={t("metricMap.sign")}>
                <Select
                  value={selectedEdge.data!.sign}
                  disabled={!canEdit}
                  onChange={(e) => patchEdge({ sign: e.target.value as Sign })}
                >
                  <option value="+">{t("metricMap.signs.plus")}</option>
                  <option value="-">{t("metricMap.signs.minus")}</option>
                  <option value="?">{t("metricMap.signs.unknown")}</option>
                </Select>
              </Field>
              <Field label={t("metricMap.note")}>
                <Textarea
                  rows={5}
                  value={selectedEdge.data!.note}
                  disabled={!canEdit}
                  onChange={(e) => patchEdge({ note: e.target.value })}
                />
              </Field>
            </>
          ) : (
            <p className="muted">{t("metricMap.nothingSelected")}</p>
          )}
          {canEdit && (selectedNode || selectedEdge) && (
            <Button variant="danger" size="sm" icon={<Trash2 size={14} />} onClick={removeSelected}>
              {t("metricMap.deleteSelected")}
            </Button>
          )}
        </Card>
      </div>
    </PageBody>
  );
}
