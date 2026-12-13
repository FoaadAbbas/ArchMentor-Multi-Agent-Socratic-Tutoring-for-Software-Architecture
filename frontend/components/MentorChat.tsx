"use client";

import { Fragment, useEffect, useRef, useState } from "react";

import type { SocraticMessage } from "@/lib/types";

interface Props {
  messages: SocraticMessage[];
  onSend: (text: string) => void;
  sending: boolean;
  enabled: boolean;
  dirty?: boolean;
  onReEvaluate?: () => void;
}

const STRATEGY_LABEL: Record<string, string> = {
  decomposition: "Decomposition",
  trade_off: "Trade-off",
  edge_case: "Edge case",
  hint: "Hint",
  congratulate: "Well done",
};

/** Minimal inline formatter: `code` and **bold**. */
function Rich({ text }: { text: string }) {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((p, i) => {
        if (p.startsWith("`") && p.endsWith("`"))
          return (
            <code key={i} className="rounded bg-slate-200 px-1 font-mono text-[0.85em] font-semibold dark:bg-slate-700">
              {p.slice(1, -1)}
            </code>
          );
        if (p.startsWith("**") && p.endsWith("**")) return <strong key={i}>{p.slice(2, -2)}</strong>;
        return <Fragment key={i}>{p}</Fragment>;
      })}
    </>
  );
}

export default function MentorChat({ messages, onSend, sending, enabled, dirty, onReEvaluate }: Props) {
  const [text, setText] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  const submit = () => {
    const t = text.trim();
    if (!t || sending || !enabled) return;
    onSend(t);
    setText("");
  };

  return (
    <section className="card flex min-h-0 flex-col">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
        <h2 className="card-title">🦉 Socratic Mentor</h2>
        <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">asks questions, never gives answers</span>
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto scroll-thin p-4">
        {messages.length === 0 && (
          <p className="text-sm text-slate-600 dark:text-slate-300">
            The mentor will open the conversation after your first analysis.
          </p>
        )}
        {messages.map((m, i) =>
          m.role === "mentor" ? (
            <div key={i} className="max-w-[92%]">
              <div className="rounded-2xl rounded-tl-sm bg-amber-50 px-3 py-2 text-sm leading-relaxed text-slate-900 ring-1 ring-amber-200 dark:bg-amber-950/50 dark:text-amber-50 dark:ring-amber-900">
                <Rich text={m.content} />
              </div>
              {m.strategy && (
                <div className="mt-1 pl-1 text-[10px] font-bold uppercase tracking-wide text-amber-700 dark:text-amber-400">
                  {STRATEGY_LABEL[m.strategy] ?? m.strategy}
                  {m.strategy === "hint" && m.hint_level ? ` · level ${m.hint_level}/3` : ""}
                </div>
              )}
            </div>
          ) : (
            <div key={i} className="ml-auto max-w-[85%] rounded-2xl rounded-tr-sm bg-indigo-600 px-3 py-2 text-sm leading-relaxed text-white">
              {m.content}
            </div>
          ),
        )}
        {sending && <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">Mentor is thinking…</div>}
        <div ref={endRef} />
      </div>
      {dirty && onReEvaluate && (
        <div className="flex items-center justify-between gap-2 border-t border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-100">
          <span>You edited the graph — mentor still sees the previous metrics.</span>
          <button type="button" className="btn-success shrink-0 !px-2 !py-1 text-[11px]" onClick={onReEvaluate}>
            ↻ Re-Evaluate
          </button>
        </div>
      )}
      <div className="flex gap-2 border-t border-slate-200 p-3 dark:border-slate-800">
        <input
          className="input"
          placeholder={enabled ? "Reply to the mentor…" : "Analyze requirements first"}
          value={text}
          disabled={!enabled}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && submit()}
        />
        <button className="btn-primary" onClick={submit} disabled={!enabled || sending || !text.trim()}>
          Send
        </button>
      </div>
    </section>
  );
}
