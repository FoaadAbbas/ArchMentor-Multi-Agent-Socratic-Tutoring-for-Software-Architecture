"use client";

import { useState } from "react";

import { SAMPLE_PROMPTS } from "@/lib/samples";
import type { Requirements } from "@/lib/types";

interface Props {
  text: string;
  onTextChange: (t: string) => void;
  onAnalyze: () => void;
  analyzing: boolean;
  requirements: Requirements | null;
}

function Section({ title, items, tone }: { title: string; items: string[]; tone: string }) {
  if (!items.length) return null;
  return (
    <div>
      <div className={`mb-1 text-xs font-bold uppercase tracking-wide ${tone}`}>{title}</div>
      <ul className="list-disc space-y-0.5 pl-5 text-sm text-slate-800 dark:text-slate-200">
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </div>
  );
}

export default function RequirementsPanel({ text, onTextChange, onAnalyze, analyzing, requirements }: Props) {
  const [showParsed, setShowParsed] = useState(true);
  return (
    <section className="card p-4">
      <h2 className="card-title">1 · Requirements</h2>
      <div className="mt-3 flex flex-wrap gap-2">
        {SAMPLE_PROMPTS.map((s) => (
          <button key={s.title} className="btn-ghost !px-2 !py-1 text-xs" onClick={() => onTextChange(s.text)}>
            <span>{s.emoji}</span> {s.title}
          </button>
        ))}
      </div>
      <textarea
        className="input mt-3 h-32 resize-y text-sm leading-relaxed"
        placeholder="Describe the system you want to build…"
        value={text}
        onChange={(e) => onTextChange(e.target.value)}
      />
      <button className="btn-primary mt-3 w-full" onClick={onAnalyze} disabled={analyzing || text.trim().length < 3}>
        {analyzing ? "Running agents…" : "✨ Analyze & Generate"}
      </button>

      {requirements && (
        <div className="mt-4 border-t border-slate-200 pt-3 dark:border-slate-800">
          <button
            className="flex w-full items-center justify-between text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-slate-300"
            onClick={() => setShowParsed((v) => !v)}
          >
            Agent 1 · Parsed requirements <span>{showParsed ? "▾" : "▸"}</span>
          </button>
          {showParsed && (
            <div className="mt-2 space-y-3">
              <Section title="Functional" items={requirements.functional_requirements} tone="text-indigo-700 dark:text-indigo-300" />
              <Section
                title="Architecturally significant"
                items={requirements.architecturally_significant_requirements}
                tone="text-teal-700 dark:text-teal-300"
              />
              {requirements.logical_components.length > 0 && (
                <div>
                  <div className="mb-1 text-xs font-bold uppercase tracking-wide text-violet-700 dark:text-violet-300">
                    Logical components
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {requirements.logical_components.map((c) => (
                      <span key={c} className="badge bg-violet-100 normal-case text-violet-800 dark:bg-violet-900 dark:text-violet-100">
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              <Section title="Clarifying questions" items={requirements.missing_info_questions} tone="text-amber-700 dark:text-amber-300" />
            </div>
          )}
        </div>
      )}
    </section>
  );
}
