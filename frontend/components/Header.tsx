"use client";

interface Props {
  dark: boolean;
  onToggleTheme: () => void;
  provider: string | null;
  backendOnline: boolean | null;
}

export default function Header({ dark, onToggleTheme, provider, backendOnline }: Props) {
  return (
    <header className="flex h-16 items-center justify-between border-b border-slate-200 bg-white px-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-lg text-white">🎓</div>
        <div>
          <h1 className="text-lg font-extrabold leading-tight tracking-tight">ArchMentor</h1>
          <p className="text-xs font-medium text-slate-600 dark:text-slate-400">
            Multi-agent Socratic tutoring for React / Next.js architecture
          </p>
        </div>
      </div>
      <div className="flex items-center gap-3">
        <span
          className={`badge normal-case ${
            backendOnline === false
              ? "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-100"
              : "bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-100"
          }`}
          title="LLM provider used by the agents"
        >
          {backendOnline === false ? "backend offline" : provider ? `LLM: ${provider}` : "connecting…"}
        </span>
        <button className="btn-ghost !px-2.5" onClick={onToggleTheme} aria-label="Toggle dark mode" title="Toggle dark / light mode">
          {dark ? "☀️" : "🌙"}
        </button>
      </div>
    </header>
  );
}
