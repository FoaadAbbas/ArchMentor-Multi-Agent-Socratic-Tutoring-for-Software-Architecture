"use client";

import { useEffect, useState } from "react";

import {
  NODE_TYPES,
  RELATION_TYPES,
  type ArchEdge,
  type ArchitectureGraph,
  type RelationType,
} from "@/lib/types";
import { TYPE_BADGE } from "@/lib/ui";

interface Props {
  architecture: ArchitectureGraph;
  dirty: boolean;
  evaluating: boolean;
  onChange: (arch: ArchitectureGraph) => void;
  onEditNode: (id: string | null) => void;
  onReEvaluate: (arch: ArchitectureGraph) => void;
}

/** Validates user-provided JSON against the ArchitectureGraph contract. */
export function parseArchitectureJson(text: string): ArchitectureGraph {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch (e) {
    throw new Error(`Invalid JSON: ${(e as Error).message}`);
  }
  const obj = data as Partial<ArchitectureGraph>;
  if (!obj || !Array.isArray(obj.nodes) || !Array.isArray(obj.edges)) {
    throw new Error('JSON must be an object with "nodes" and "edges" arrays.');
  }
  const ids = new Set<string>();
  const nodes = obj.nodes.map((n, i) => {
    if (!n || typeof n.id !== "string" || !n.id) throw new Error(`nodes[${i}] needs a string "id".`);
    if (ids.has(n.id)) throw new Error(`Duplicate node id "${n.id}".`);
    if (!NODE_TYPES.includes(n.type)) throw new Error(`nodes[${i}].type must be one of: ${NODE_TYPES.join(", ")}.`);
    ids.add(n.id);
    const list = (v: unknown) => (Array.isArray(v) ? v.map(String) : []);
    return {
      id: n.id,
      name: typeof n.name === "string" && n.name ? n.name : n.id,
      type: n.type,
      responsibilities: list(n.responsibilities),
      methods_or_hooks: list(n.methods_or_hooks),
      shared_state: list(n.shared_state),
    };
  });
  const edges = obj.edges.map((e, i) => {
    if (!e || !ids.has(e.source) || !ids.has(e.target)) {
      throw new Error(`edges[${i}] references an unknown node (${e?.source} -> ${e?.target}).`);
    }
    if (!RELATION_TYPES.includes(e.relation)) {
      throw new Error(`edges[${i}].relation must be one of: ${RELATION_TYPES.join(", ")}.`);
    }
    return { source: e.source, target: e.target, relation: e.relation };
  });
  return { nodes, edges };
}

export default function ArchitectureEditor({
  architecture,
  dirty,
  evaluating,
  onChange,
  onEditNode,
  onReEvaluate,
}: Props) {
  const [tab, setTab] = useState<"visual" | "json">("visual");
  const [draft, setDraft] = useState("");
  const [draftDirty, setDraftDirty] = useState(false);
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [newEdge, setNewEdge] = useState<ArchEdge>({ source: "", target: "", relation: "imports" });

  useEffect(() => {
    if (!draftDirty) setDraft(JSON.stringify(architecture, null, 2));
  }, [architecture, draftDirty]);

  const applyJson = (): ArchitectureGraph | null => {
    try {
      const parsed = parseArchitectureJson(draft);
      setJsonError(null);
      setDraftDirty(false);
      onChange(parsed);
      return parsed;
    } catch (e) {
      setJsonError((e as Error).message);
      return null;
    }
  };

  const reEvaluate = () => {
    if (tab === "json" && draftDirty) {
      const parsed = applyJson();
      if (parsed) onReEvaluate(parsed);
      return;
    }
    onReEvaluate(architecture);
  };

  const addEdge = () => {
    if (!newEdge.source || !newEdge.target) return;
    const exists = architecture.edges.some(
      (e) => e.source === newEdge.source && e.target === newEdge.target && e.relation === newEdge.relation,
    );
    if (!exists) onChange({ ...architecture, edges: [...architecture.edges, newEdge] });
    setNewEdge({ ...newEdge, source: "", target: "" });
  };

  const removeEdge = (idx: number) =>
    onChange({ ...architecture, edges: architecture.edges.filter((_, i) => i !== idx) });

  const nameOf = (id: string) => architecture.nodes.find((n) => n.id === id)?.name ?? id;

  return (
    <section className="card flex min-h-0 flex-col p-4">
      <div className="flex items-center justify-between">
        <h2 className="card-title">2 · Architecture Editor</h2>
        <div className="flex rounded-lg border border-slate-300 p-0.5 text-xs font-semibold dark:border-slate-700">
          {(["visual", "json"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`rounded-md px-3 py-1 ${
                tab === t
                  ? "bg-indigo-600 text-white"
                  : "text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
              }`}
            >
              {t === "visual" ? "Nodes & Edges" : "JSON"}
            </button>
          ))}
        </div>
      </div>

      {tab === "visual" ? (
        <div className="mt-3 min-h-0 flex-1 space-y-4 overflow-auto scroll-thin pr-1">
          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="label !mb-0">Nodes ({architecture.nodes.length})</span>
              <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => onEditNode(null)}>
                + Add node
              </button>
            </div>
            <ul className="space-y-1">
              {architecture.nodes.map((n) => (
                <li key={n.id}>
                  <button
                    onClick={() => onEditNode(n.id)}
                    className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-200 px-2 py-1.5 text-left text-sm hover:border-indigo-400 hover:bg-indigo-50 dark:border-slate-800 dark:hover:border-indigo-500 dark:hover:bg-slate-800"
                  >
                    <span className="truncate font-semibold">{n.name}</span>
                    <span className="flex shrink-0 items-center gap-2">
                      <span className="text-xs text-slate-500 dark:text-slate-400">{n.responsibilities.length} resp.</span>
                      <span className={`badge ${TYPE_BADGE[n.type]}`}>{n.type}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <span className="label">Edges ({architecture.edges.length})</span>
            <div className="mb-2 grid grid-cols-[1fr_auto_1fr_auto] items-center gap-1">
              <select
                className="input !px-1 !py-1 text-xs"
                value={newEdge.source}
                onChange={(e) => setNewEdge({ ...newEdge, source: e.target.value })}
              >
                <option value="">source…</option>
                {architecture.nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.name}
                  </option>
                ))}
              </select>
              <select
                className="input !px-1 !py-1 text-xs"
                value={newEdge.relation}
                onChange={(e) => setNewEdge({ ...newEdge, relation: e.target.value as RelationType })}
              >
                {RELATION_TYPES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
              <select
                className="input !px-1 !py-1 text-xs"
                value={newEdge.target}
                onChange={(e) => setNewEdge({ ...newEdge, target: e.target.value })}
              >
                <option value="">target…</option>
                {architecture.nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.name}
                  </option>
                ))}
              </select>
              <button className="btn-ghost !px-2 !py-1 text-xs" onClick={addEdge} disabled={!newEdge.source || !newEdge.target}>
                Add
              </button>
            </div>
            <ul className="space-y-1">
              {architecture.edges.map((e, i) => (
                <li
                  key={`${e.source}-${e.target}-${e.relation}-${i}`}
                  className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 px-2 py-1 text-xs dark:border-slate-800"
                >
                  <span className="truncate">
                    <span className="font-semibold">{nameOf(e.source)}</span>
                    <span className="mx-1 font-mono text-indigo-600 dark:text-indigo-400">—{e.relation}→</span>
                    <span className="font-semibold">{nameOf(e.target)}</span>
                  </span>
                  <button
                    className="shrink-0 rounded px-1.5 font-bold text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950"
                    onClick={() => removeEdge(i)}
                    aria-label="Remove edge"
                  >
                    ✕
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      ) : (
        <div className="mt-3 flex min-h-0 flex-1 flex-col gap-2">
          <textarea
            className="input min-h-[260px] flex-1 resize-none font-mono text-xs leading-relaxed"
            spellCheck={false}
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value);
              setDraftDirty(true);
            }}
          />
          {jsonError && <p className="text-xs font-semibold text-red-600 dark:text-red-400">{jsonError}</p>}
          <div className="flex gap-2">
            <button className="btn-ghost flex-1 text-xs" onClick={applyJson} disabled={!draftDirty}>
              Apply JSON
            </button>
            <button
              className="btn-ghost flex-1 text-xs"
              disabled={!draftDirty}
              onClick={() => {
                setDraftDirty(false);
                setJsonError(null);
              }}
            >
              Discard changes
            </button>
          </div>
        </div>
      )}

      <button className="btn-success mt-3 w-full" onClick={reEvaluate} disabled={evaluating}>
        {evaluating ? "Evaluating…" : "↻ Re-Evaluate Architecture"}
        {(dirty || draftDirty) && !evaluating && (
          <span className="rounded-full bg-white/25 px-2 text-[10px] uppercase">unsaved changes</span>
        )}
      </button>
    </section>
  );
}
