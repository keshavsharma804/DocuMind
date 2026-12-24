"use client";

import { useMemo, useState } from "react";

export const DIAGRAM_LIMITS = {
  MAX_NODES: 40,
  MAX_EDGES: 80,
  MAX_GROUPS: 10,
  MAX_LABEL_LENGTH: 120,
  MAX_TITLE_LENGTH: 200,
  MAX_DESCRIPTION_LENGTH: 1000,
} as const;

export interface DiagramEvidenceRef {
  source_id: string;
  block_id?: string | null;
  locator?: string | null;
}

export interface DiagramNode {
  node_id: string;
  label: string;
  kind?: string;
  group_id?: string | null;
  evidence_refs?: DiagramEvidenceRef[];
}

export interface DiagramEdge {
  edge_id: string;
  from_node: string;
  to_node: string;
  label?: string | null;
  style?: "solid" | "dashed" | "dotted";
  evidence_refs?: DiagramEvidenceRef[];
}

export interface DiagramGroup {
  group_id: string;
  label: string;
  parent_group_id?: string | null;
}

export interface DiagramSpecData {
  schema_version?: string;
  diagram_id: string;
  diagram_type: string;
  title: string;
  description: string;
  alt_text: string;
  layout?: "TB" | "LR" | "BT" | "RL";
  groups?: DiagramGroup[];
  nodes: DiagramNode[];
  edges: DiagramEdge[];
  evidence_refs?: DiagramEvidenceRef[];
  provenance_kind?: string;
}

export function validateDiagramSpec(spec: DiagramSpecData): string[] {
  const errors: string[] = [];
  if (!spec.title.trim() || spec.title.length > DIAGRAM_LIMITS.MAX_TITLE_LENGTH) {
    errors.push(`Title must be 1-${DIAGRAM_LIMITS.MAX_TITLE_LENGTH} characters.`);
  }
  if (!spec.description.trim() || spec.description.length > DIAGRAM_LIMITS.MAX_DESCRIPTION_LENGTH) {
    errors.push(`Description must be 1-${DIAGRAM_LIMITS.MAX_DESCRIPTION_LENGTH} characters.`);
  }
  if (spec.nodes.length > DIAGRAM_LIMITS.MAX_NODES) {
    errors.push(`Too many nodes (max ${DIAGRAM_LIMITS.MAX_NODES}).`);
  }
  if (spec.edges.length > DIAGRAM_LIMITS.MAX_EDGES) {
    errors.push(`Too many edges (max ${DIAGRAM_LIMITS.MAX_EDGES}).`);
  }
  if ((spec.groups?.length ?? 0) > DIAGRAM_LIMITS.MAX_GROUPS) {
    errors.push(`Too many groups (max ${DIAGRAM_LIMITS.MAX_GROUPS}).`);
  }

  const groupIds = new Set<string>();
  for (const g of spec.groups ?? []) {
    if (groupIds.has(g.group_id)) errors.push(`Duplicate group ID: ${g.group_id}`);
    groupIds.add(g.group_id);
  }

  const nodeIds = new Set<string>();
  for (const n of spec.nodes) {
    if (!n.label.trim() || n.label.length > DIAGRAM_LIMITS.MAX_LABEL_LENGTH) {
      errors.push(`Node "${n.node_id}" label must be 1-${DIAGRAM_LIMITS.MAX_LABEL_LENGTH} chars.`);
    }
    if (nodeIds.has(n.node_id)) errors.push(`Duplicate node ID: ${n.node_id}`);
    if (n.group_id && !groupIds.has(n.group_id)) {
      errors.push(`Node "${n.node_id}" references unknown group "${n.group_id}".`);
    }
    nodeIds.add(n.node_id);
  }

  const edgeIds = new Set<string>();
  for (const e of spec.edges) {
    if (edgeIds.has(e.edge_id)) errors.push(`Duplicate edge ID: ${e.edge_id}`);
    if (!nodeIds.has(e.from_node)) errors.push(`Edge "${e.edge_id}" has unknown source "${e.from_node}".`);
    if (!nodeIds.has(e.to_node)) errors.push(`Edge "${e.edge_id}" has unknown target "${e.to_node}".`);
    edgeIds.add(e.edge_id);
  }
  return errors;
}

function SafeDiagramSvg({ spec }: { spec: DiagramSpecData }) {
  const isLR = spec.layout === "LR" || spec.diagram_type === "timeline";
  const boxW = 160;
  const boxH = 44;
  const gap = 42;
  const pad = 24;

  const positions = useMemo(() => {
    const map = new Map<string, { x: number; y: number }>();
    spec.nodes.forEach((n, i) => {
      const col = isLR ? i : 0;
      const row = isLR ? 0 : i;
      map.set(n.node_id, {
        x: pad + col * (boxW + gap),
        y: pad + row * (boxH + gap),
      });
    });
    return map;
  }, [isLR, spec.nodes]);

  const width = isLR
    ? Math.max(320, pad * 2 + spec.nodes.length * boxW + Math.max(0, spec.nodes.length - 1) * gap)
    : Math.max(320, pad * 2 + boxW + 80);
  const height = isLR
    ? pad * 2 + boxH + 40
    : Math.max(120, pad * 2 + spec.nodes.length * boxH + Math.max(0, spec.nodes.length - 1) * gap);

  return (
    <svg
      role="img"
      aria-label={spec.alt_text || spec.title}
      viewBox={`0 0 ${width} ${height}`}
      className="h-auto max-w-full rounded-lg border border-[var(--line-light)] bg-[var(--white)]"
    >
      <defs>
        <marker
          id={`arrow-${spec.diagram_id}`}
          viewBox="0 0 10 10"
          refX="9"
          refY="5"
          markerWidth="6"
          markerHeight="6"
          orient="auto-start-reverse"
        >
          <path d="M 0 0 L 10 5 L 0 10 z" fill="#4B5563" />
        </marker>
      </defs>
      {spec.edges.map((edge) => {
        const from = positions.get(edge.from_node);
        const to = positions.get(edge.to_node);
        if (!from || !to) return null;
        const x1 = isLR ? from.x + boxW : from.x + boxW / 2;
        const y1 = isLR ? from.y + boxH / 2 : from.y + boxH;
        const x2 = isLR ? to.x : to.x + boxW / 2;
        const y2 = isLR ? to.y + boxH / 2 : to.y;
        return (
          <g key={edge.edge_id}>
            <line
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              stroke="#4B5563"
              strokeWidth="1.5"
              strokeDasharray={edge.style === "dotted" ? "4 3" : undefined}
              markerEnd={`url(#arrow-${spec.diagram_id})`}
            />
            {edge.label && (
              <text
                x={(x1 + x2) / 2 + 6}
                y={(y1 + y2) / 2 - 4}
                fontSize="10"
                fill="#4B5563"
              >
                {edge.label}
              </text>
            )}
          </g>
        );
      })}
      {spec.nodes.map((node) => {
        const pos = positions.get(node.node_id);
        if (!pos) return null;
        return (
          <g key={node.node_id}>
            <rect
              x={pos.x}
              y={pos.y}
              width={boxW}
              height={boxH}
              rx={node.kind === "start_end" ? 20 : 8}
              fill="#F8FAF8"
              stroke="#1F5F4A"
              strokeWidth="1.25"
            />
            <text
              x={pos.x + boxW / 2}
              y={pos.y + boxH / 2 + 4}
              textAnchor="middle"
              fontSize="12"
              fontWeight="500"
              fill="#141414"
            >
              {node.label.slice(0, 22)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

interface DiagramViewerProps {
  title: string;
  description: string;
  diagramType: string;
  spec?: DiagramSpecData | null;
  onSaveSpec?: (next: DiagramSpecData) => Promise<void> | void;
}

export function DiagramViewer({
  title,
  description,
  diagramType,
  spec,
  onSaveSpec,
}: DiagramViewerProps) {
  const [expanded, setExpanded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<DiagramSpecData | null>(spec ?? null);
  const [saving, setSaving] = useState(false);

  if (!spec) {
    return (
      <div className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-4">
        <p className="font-mono-tech text-[11px] text-[var(--ink-soft)]">
          Diagram placeholder · {diagramType.replace(/_/g, " ")}
        </p>
        <p className="mt-1 text-sm font-semibold text-[var(--ink)]">{title}</p>
        <p className="mt-1 text-xs text-[var(--ink-muted)]">{description}</p>
      </div>
    );
  }

  const current = editing && draft ? draft : spec;
  const validationErrors = validateDiagramSpec(current);

  const handleAddNode = () => {
    if (!draft) return;
    const idx = draft.nodes.length + 1;
    setDraft({
      ...draft,
      nodes: [...draft.nodes, { node_id: `node_${idx}`, label: `Node ${idx}`, kind: "process" }],
    });
  };

  const handleSave = async () => {
    if (!draft || validationErrors.length > 0 || !onSaveSpec) return;
    setSaving(true);
    await onSaveSpec(draft);
    setSaving(false);
    setEditing(false);
  };

  return (
    <div className="rounded-xl border border-[var(--line)] bg-[var(--white)] p-4">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-mono-tech text-[11px] text-[var(--ink-soft)]">
            {current.diagram_type.replace(/_/g, " ")} · {current.nodes.length} nodes ·{" "}
            {current.edges.length} edges
          </p>
          <h4 className="text-sm font-semibold text-[var(--ink)]">{current.title}</h4>
          <p className="mt-0.5 text-xs text-[var(--ink-muted)]">{current.description}</p>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setExpanded(true)}
            className="rounded-md border border-[var(--line)] px-2.5 py-1 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
          >
            Expand
          </button>
          {onSaveSpec && (
            <button
              type="button"
              onClick={() => {
                setDraft(spec);
                setEditing((e) => !e);
              }}
              className="rounded-md border border-[var(--line)] px-2.5 py-1 text-xs font-medium text-[var(--ink)] hover:bg-[var(--paper-warm)]"
            >
              {editing ? "Cancel" : "Edit diagram"}
            </button>
          )}
        </div>
      </div>

      {validationErrors.length > 0 && (
        <div
          role="alert"
          className="mb-3 rounded-lg border border-[#E7C7C2] bg-[var(--danger-bg)] px-3 py-2 text-xs text-[var(--danger)]"
        >
          {validationErrors.join(" ")}
        </div>
      )}

      <div className="overflow-x-auto">
        <SafeDiagramSvg spec={current} />
      </div>

      {editing && draft && (
        <div className="mt-4 space-y-3 border-t border-[var(--line-light)] pt-3">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <input
              type="text"
              value={draft.title}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              aria-label="Diagram title"
              className="rounded-md border border-[var(--line)] px-2.5 py-1.5 text-xs"
            />
            <input
              type="text"
              value={draft.description}
              onChange={(e) => setDraft({ ...draft, description: e.target.value })}
              aria-label="Diagram description"
              className="rounded-md border border-[var(--line)] px-2.5 py-1.5 text-xs"
            />
          </div>
          <div className="space-y-1.5">
            {draft.nodes.map((node, i) => (
              <div key={node.node_id} className="flex items-center gap-2">
                <span className="font-mono-tech w-24 truncate text-[10px] text-[var(--ink-soft)]">
                  {node.node_id}
                </span>
                <input
                  type="text"
                  value={node.label}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      nodes: draft.nodes.map((n, j) =>
                        j === i ? { ...n, label: e.target.value } : n,
                      ),
                    })
                  }
                  aria-label={`Node ${node.node_id} label`}
                  className="flex-1 rounded-md border border-[var(--line)] px-2 py-1 text-xs"
                />
                <button
                  type="button"
                  onClick={() =>
                    setDraft({
                      ...draft,
                      nodes: draft.nodes.filter((_, j) => j !== i),
                      edges: draft.edges.filter(
                        (ed) => ed.from_node !== node.node_id && ed.to_node !== node.node_id,
                      ),
                    })
                  }
                  className="rounded border border-[#E7C7C2] px-2 py-1 text-[11px] text-[var(--danger)]"
                >
                  Remove
                </button>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={handleAddNode}
              disabled={draft.nodes.length >= DIAGRAM_LIMITS.MAX_NODES}
              className="rounded-md border border-[var(--line)] px-2.5 py-1 text-xs font-medium hover:bg-[var(--paper-warm)] disabled:opacity-50"
            >
              + Add node
            </button>
            <button
              type="button"
              onClick={() => void handleSave()}
              disabled={saving || validationErrors.length > 0}
              className="rounded-md bg-[var(--accent)] px-3 py-1 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
            >
              {saving ? "Saving…" : "Save diagram"}
            </button>
          </div>
        </div>
      )}

      {expanded && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={current.title}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
        >
          <div className="max-h-[90vh] w-full max-w-4xl overflow-auto rounded-2xl bg-[var(--white)] p-5 shadow-xl">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-base font-semibold text-[var(--ink)]">{current.title}</h3>
              <button
                type="button"
                onClick={() => setExpanded(false)}
                className="rounded-md border border-[var(--line)] px-2.5 py-1 text-xs font-medium hover:bg-[var(--paper-warm)]"
              >
                Close
              </button>
            </div>
            <SafeDiagramSvg spec={current} />
            <p className="mt-2 text-xs text-[var(--ink-muted)]">{current.alt_text}</p>
          </div>
        </div>
      )}
    </div>
  );
}
