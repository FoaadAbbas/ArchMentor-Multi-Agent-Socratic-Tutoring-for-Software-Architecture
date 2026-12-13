"use client";

import { useEffect, useState } from "react";

import { getLlmOverride, setLlmOverride } from "@/lib/api";
import type { HealthResponse, OverrideProvider } from "@/lib/types";

interface Props {
  open: boolean;
  health: HealthResponse | null;
  backendOnline: boolean | null;
  probing: boolean;
  onProbe: () => Promise<void>;
  onOverrideSaved: () => Promise<void>;
  onClose: () => void;
}

const DEFAULT_MODEL_HINT: Record<OverrideProvider, string> = {
  "": "",
  gemini: "gemini-4-neon",
  groq: "llama-3.3-70b-versatile",
  openai: "gpt-4o-mini",
  openrouter: "meta-llama/llama-3.3-70b-instruct:free",
  mock: "rule-based",
};

export default function LlmSettingsModal({
  open,
  health,
  backendOnline,
  probing,
  onProbe,
  onOverrideSaved,
  onClose,
}: Props) {
  const [provider, setProvider] = useState<OverrideProvider>("");
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const saved = getLlmOverride();
    setProvider(saved.provider);
    setApiKey(saved.apiKey);
    setModel(saved.model);
    setFormError(null);
  }, [open]);

  if (!open) return null;

  const needsKey = provider !== "" && provider !== "mock";
  const status = health?.llm_status ?? "untested";

  const saveAndTest = async () => {
    if (needsKey && !apiKey.trim()) {
      setFormError("Please enter an API key for the selected provider.");
      return;
    }
    setFormError(null);
    setLlmOverride({ provider, apiKey: apiKey.trim(), model: model.trim() });
    await onOverrideSaved();
  };

  const resetToServer = async () => {
    setFormError(null);
    setProvider("");
    setApiKey("");
    setModel("");
    setLlmOverride({ provider: "", apiKey: "", model: "" });
    await onOverrideSaved();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="card max-h-[90vh] w-full max-w-lg overflow-y-auto p-5 scroll-thin" role="dialog" aria-modal="true">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-lg font-bold">LLM Connection &amp; Diagnostics</h2>
          <button className="btn-ghost !px-2 !py-1 text-xs" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>

        {/* Live Status Summary */}
        <div className="mt-4 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm dark:border-slate-800 dark:bg-slate-950">
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-slate-600 dark:text-slate-300">Provider</span>
            <span className="font-bold">
              {backendOnline === false ? "Backend offline" : health?.llm_provider ?? "Unknown"}
            </span>
          </div>
          {health?.active_model && (
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-600 dark:text-slate-300">Active model ID</span>
              <code className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-xs dark:bg-slate-800">
                {health.active_model}
              </code>
            </div>
          )}
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-slate-600 dark:text-slate-300">Status</span>
            <span
              className={`badge ${
                status === "ok"
                  ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-100"
                  : status === "failing"
                    ? "bg-amber-100 text-amber-900 dark:bg-amber-900 dark:text-amber-100"
                    : "bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-100"
              }`}
            >
              {status}
            </span>
          </div>

          {health?.last_error && (
            <div className="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-xs text-amber-950 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-100">
              <div className="font-bold uppercase tracking-wide">Last error</div>
              <pre className="mt-1 max-h-28 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px]">
                {health.last_error}
              </pre>
            </div>
          )}

          {health?.tried_models && health.tried_models.length > 0 && (
            <div className="mt-2">
              <div className="text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                Recent model attempts
              </div>
              <ul className="mt-1 space-y-1 text-xs">
                {health.tried_models.map((t, i) => (
                  <li key={`${t.model}-${i}`} className="flex items-start justify-between gap-2">
                    <code className="font-mono">{t.model}</code>
                    <span className={t.ok ? "font-bold text-emerald-700 dark:text-emerald-400" : "text-red-600 dark:text-red-400"}>
                      {t.ok ? "✓ ok" : "✕ failed"}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <button className="btn-ghost mt-2 w-full text-xs" onClick={onProbe} disabled={probing}>
            {probing ? "Testing live connection…" : "⚡ Test Live Connection"}
          </button>
        </div>

        {/* BYOK Override */}
        <div className="mt-5 border-t border-slate-200 pt-4 dark:border-slate-800">
          <h3 className="text-sm font-bold">Custom API Key (this browser tab only)</h3>
          <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">
            Stored only in <code className="font-mono">sessionStorage</code> for this tab — never saved to the server.
            Great for using a free Groq or personal Gemini key if the server quota is exhausted.
          </p>

          <div className="mt-3 space-y-3">
            <div>
              <label className="label">Provider</label>
              <select
                className="input"
                value={provider}
                onChange={(e) => setProvider(e.target.value as OverrideProvider)}
              >
                <option value="">Server default</option>
                <option value="groq">Groq (free tier, fast)</option>
                <option value="gemini">Google Gemini</option>
                <option value="openrouter">OpenRouter</option>
                <option value="openai">OpenAI</option>
                <option value="mock">Mock mode (offline rule-based)</option>
              </select>
            </div>

            {needsKey && (
              <>
                <div>
                  <label className="label">API Key</label>
                  <input
                    type="password"
                    className="input font-mono"
                    placeholder="Paste your API key…"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    autoComplete="off"
                  />
                </div>
                <div>
                  <label className="label">Model (optional)</label>
                  <input
                    className="input font-mono"
                    placeholder={DEFAULT_MODEL_HINT[provider] || "provider default"}
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                  />
                </div>
              </>
            )}

            {formError && <p className="text-xs font-semibold text-red-600 dark:text-red-400">{formError}</p>}

            <div className="flex gap-2">
              <button className="btn-primary flex-1 text-xs" onClick={saveAndTest} disabled={probing}>
                {probing ? "Testing…" : "Save & Test"}
              </button>
              <button className="btn-ghost text-xs" onClick={resetToServer} disabled={probing}>
                Reset to server default
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
