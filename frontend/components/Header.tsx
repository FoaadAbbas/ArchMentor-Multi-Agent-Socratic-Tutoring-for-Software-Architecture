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
  onOpenLlmSettings: () => void;
}

const STATUS_STYLE: Record<LlmStatus, { cls: string; suffix: string; shortSuffix: string; tip: string }> = {
  ok: {
    cls: "bg-emerald-100 text-emerald-800 hover:bg-emerald-200 dark:bg-emerald-900 dark:text-emerald-100 dark:hover:bg-emerald-800",
    suffix: "● live",
    shortSuffix: "●",
    tip: "LLM calls are succeeding — click for details or custom API key",
  },
  untested: {
    cls: "bg-slate-200 text-slate-800 hover:bg-slate-300 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700",
    suffix: "",
    shortSuffix: "",
    tip: "No LLM call has been made yet — click to test or set a custom key",
  },
  failing: {
    cls: "bg-amber-100 text-amber-900 hover:bg-amber-200 dark:bg-amber-900 dark:text-amber-100 dark:hover:bg-amber-800",
    suffix: "⚠ fallback",
    shortSuffix: "⚠",
    tip: "LLM calls are failing; using rule-based fallback — click to inspect or switch provider",
  },
  mock: {
    cls: "bg-slate-200 text-slate-800 hover:bg-slate-300 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700",
    suffix: "",
    shortSuffix: "",
    tip: "Rule-based mock mode — click to configure an API key",
  },
};

export default function Header({
  dark,
  onToggleTheme,
  provider,
  llmStatus,
  lastError,
  backendOnline,
  onOpenLlmSettings,
}: Props) {
  const style = STATUS_STYLE[llmStatus ?? "untested"];
  const fullBadge =
    backendOnline === false
      ? "backend offline"
      : provider
        ? `LLM: ${provider}${style.suffix ? ` ${style.suffix}` : ""}`
        : "connecting…";
  const shortBadge =
    backendOnline === false
      ? "offline"
      : provider
        ? `${provider.split(" ")[0]}${style.shortSuffix ? ` ${style.shortSuffix}` : ""}`
        : "…";
  const badgeCls =
    backendOnline === false
      ? "bg-red-100 text-red-800 hover:bg-red-200 dark:bg-red-900 dark:text-red-100"
      : style.cls;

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
        <button
          type="button"
          onClick={onOpenLlmSettings}
          className={`badge cursor-pointer gap-1.5 py-1 normal-case transition ${badgeCls}`}
          title={lastError ? `${style.tip}\n\n${lastError}` : style.tip}
        >
          <span className="sm:hidden">{shortBadge}</span>
          <span className="hidden sm:inline">{fullBadge}</span>
          <span aria-hidden className="opacity-70">
            ⚙
          </span>
        </button>
        <InstallButton />
        <button className="btn-ghost !px-2.5" onClick={onToggleTheme} aria-label="Toggle dark mode" title="Toggle dark / light mode">
          {dark ? "☀️" : "🌙"}
        </button>
      </div>
    </header>
  );
}
