"use client";

import { useEffect, useState } from "react";

import { NODE_TYPES, type ArchNode, type NodeType } from "@/lib/types";

interface Props {
  open: boolean;
  initial: ArchNode | null; // null -> create
  existingIds: string[];
  onSave: (node: ArchNode) => void;
  onDelete?: (id: string) => void;
  onClose: () => void;
}

const toLines = (items: string[]) => items.join("\n");
const fromLines = (text: string) =>
  text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

export default function NodeEditModal({ open, initial, existingIds, onSave, onDelete, onClose }: Props) {
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  const [type, setType] = useState<NodeType>("component");
  const [resp, setResp] = useState("");
  const [methods, setMethods] = useState("");
  const [state, setState] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setId(initial?.id ?? "");
    setName(initial?.name ?? "");
    setType(initial?.type ?? "component");
    setResp(toLines(initial?.responsibilities ?? []));
    setMethods(toLines(initial?.methods_or_hooks ?? []));
    setState(toLines(initial?.shared_state ?? []));
    setError(null);
  }, [open, initial]);

  if (!open) return null;
  const isNew = initial === null;

  const save = () => {
    const cleanId = (isNew ? id || name : id).trim().replace(/[^A-Za-z0-9_\-/]+/g, "_").toLowerCase();
    if (!name.trim()) return setError("Name is required.");
    if (!cleanId) return setError("Id is required.");
    if (isNew && existingIds.includes(cleanId)) return setError(`A node with id "${cleanId}" already exists.`);
    onSave({
      id: cleanId,
      name: name.trim(),
      type,
      responsibilities: fromLines(resp),
      methods_or_hooks: fromLines(methods),
      shared_state: fromLines(state),
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="card w-full max-w-lg p-5" role="dialog" aria-modal="true">
        <h2 className="text-lg font-bold">{isNew ? "Add node" : `Edit “${initial?.name}”`}</h2>
        <div className="mt-4 grid grid-cols-2 gap-3">
          <div>
            <label className="label">Id</label>
            <input
              className="input font-mono"
              value={id}
              disabled={!isNew}
              placeholder="auto from name"
              onChange={(e) => setId(e.target.value)}
            />
          </div>
          <div>
            <label className="label">Type</label>
            <select className="input" value={type} onChange={(e) => setType(e.target.value as NodeType)}>
              {NODE_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>
          <div className="col-span-2">
            <label className="label">Name</label>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. CartSummary" />
          </div>
          <div className="col-span-2">
            <label className="label">Responsibilities (one per line)</label>
            <textarea className="input h-24 font-mono text-xs" value={resp} onChange={(e) => setResp(e.target.value)} />
          </div>
          <div>
            <label className="label">Methods / hooks</label>
            <textarea className="input h-20 font-mono text-xs" value={methods} onChange={(e) => setMethods(e.target.value)} />
          </div>
          <div>
            <label className="label">Shared state</label>
            <textarea className="input h-20 font-mono text-xs" value={state} onChange={(e) => setState(e.target.value)} />
          </div>
        </div>
        {error && <p className="mt-3 text-sm font-semibold text-red-600 dark:text-red-400">{error}</p>}
        <div className="mt-5 flex items-center justify-between">
          <div>
            {!isNew && onDelete && (
              <button className="btn-danger" onClick={() => onDelete(initial!.id)}>
                Delete node
              </button>
            )}
          </div>
          <div className="flex gap-2">
            <button className="btn-ghost" onClick={onClose}>
              Cancel
            </button>
            <button className="btn-primary" onClick={save}>
              Save
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
