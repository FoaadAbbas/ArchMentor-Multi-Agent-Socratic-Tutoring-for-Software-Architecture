"use client";

import type { LlmStatus } from "@/lib/types";

import InstallButton from "./InstallButton";

interface Props {
  dark: boolean;
  onToggleTheme: () => void;
  provider: string | null;
  llmStatus: LlmStatus | null;
  lastError: string | null;
  backendOnline: boolean | null;
}

const STATUS_STYLE: Record<LlmStatus, { cls: string; suffix: string; tip: string }> = {
  ok: {
    cls: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-100",
    suffix: "● live",
    tip: "LLM calls are succeeding",
  },
  untested: {
    cls: "bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-100",
    suffix: "",
    tip: "No LLM call has been made yet",
  },
  failing: {
    cls: "bg-amber-100 text-amber-900 dark:bg-amber-900 dark:text-amber-100",
    suffix: "⚠ failing → rule-based fallback",
    tip: "LLM calls are failing; agents are using deterministic rule-based fallbacks",
  },
  mock: {
    cls: "bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-100",
    suffix: "",
    tip: "No API key configured; agents use deterministic rule-based logic",
  },
};

export default function Header({ dark, onToggleTheme, provider, llmStatus, lastError, backendOnline }: Props) {
  const style = STATUS_STYLE[llmStatus ?? "untested"];
  const badgeText =
    backendOnline === false
      ? "backend offline"
      : provider
        ? `LLM: ${provider}${style.suffix ? ` ${style.suffix}` : ""}`
        : "connecting…";
  const badgeCls =
    backendOnline === false ? "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-100" : style.cls;

  return (
    <header className="flex min-h-16 items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 pt-[env(safe-area-inset-top)] sm:px-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-lg text-white">🎓</div>
        <div className="min-w-0">
          <h1 className="text-lg font-extrabold leading-tight tracking-tight">ArchMentor</h1>
          <p className="hidden truncate text-xs font-medium text-slate-600 sm:block dark:text-slate-400">
            Multi-agent Socratic tutoring for React / Next.js architecture
          </p>
        </div>
      </div>
      <div className="flex items-center gap-2 sm:gap-3">
        <span
          className={`badge hidden normal-case md:inline-flex ${badgeCls}`}
          title={lastError ? `${style.tip}\n\n${lastError}` : style.tip}
        >
          {badgeText}
        </span>
        <InstallButton />
        <button className="btn-ghost !px-2.5" onClick={onToggleTheme} aria-label="Toggle dark mode" title="Toggle dark / light mode">
          {dark ? "☀️" : "🌙"}
        </button>
      </div>
    </header>
  );
}
