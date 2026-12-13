"use client";

import { useEffect, useState } from "react";

import { RELATION_TYPES, type ArchEdge, type RelationType } from "@/lib/types";

interface Props {
  open: boolean;
  edge: ArchEdge | null;
  sourceName: string;
  targetName: string;
  onSave: (edge: ArchEdge) => void;
  onDelete: () => void;
  onClose: () => void;
}

export default function EdgeEditModal({ open, edge, sourceName, targetName, onSave, onDelete, onClose }: Props) {
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [relation, setRelation] = useState<RelationType>("imports");
  const [reversed, setReversed] = useState(false);

  useEffect(() => {
    if (!open || !edge) return;
    setSource(edge.source);
    setTarget(edge.target);
    setRelation(edge.relation);
    setReversed(false);
  }, [open, edge]);

  if (!open || !edge) return null;

  const fromLabel = reversed ? targetName : sourceName;
  const toLabel = reversed ? sourceName : targetName;

  const reverse = () => {
    setSource(target);
    setTarget(source);
    setReversed((r) => !r);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="card w-full max-w-md p-5" role="dialog" aria-modal="true">
        <h2 className="text-lg font-bold">Edit Dependency Edge</h2>

        <div className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-950">
          <div className="min-w-0 truncate">
            <span className="font-bold">{fromLabel}</span>
            <span className="mx-2 font-mono text-indigo-600 dark:text-indigo-400">→</span>
            <span className="font-bold">{toLabel}</span>
          </div>
          <button className="btn-ghost shrink-0 !px-2 !py-1 text-xs" onClick={reverse} type="button">
            ⇄ Reverse
          </button>
        </div>

        <div className="mt-4">
          <label className="label">Relation</label>
          <select
            className="input"
            value={relation}
            onChange={(e) => setRelation(e.target.value as RelationType)}
          >
            {RELATION_TYPES.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </div>

        <div className="mt-5 flex items-center justify-between">
          <button className="btn-danger" onClick={onDelete} type="button">
            Delete edge
          </button>
          <div className="flex gap-2">
            <button className="btn-ghost" onClick={onClose} type="button">
              Cancel
            </button>
            <button
              className="btn-primary"
              onClick={() => onSave({ source, target, relation })}
              type="button"
            >
              Save
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
