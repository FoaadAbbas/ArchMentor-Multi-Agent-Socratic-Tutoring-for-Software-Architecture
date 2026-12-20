"use client";

import { useRef, useState } from "react";

import { SAMPLE_PROMPTS } from "@/lib/samples";
import type { Requirements } from "@/lib/types";

const MAX_FILES = 5;
const MAX_FILE_BYTES = 5 * 1024 * 1024;
const ACCEPT_EXTS = ".txt,.md,.markdown,.pdf,.docx,.json,.yaml,.yml,.csv,.mmd,.mermaid,.png,.jpg,.jpeg,.webp";

interface Props {
  text: string;
  onTextChange: (t: string) => void;
  files: File[];
  onFilesChange: (files: File[]) => void;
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

function fileIcon(name: string): string {
  const lower = name.toLowerCase();
  if (lower.endsWith(".json")) return "🧩";
  if (/\.(png|jpg|jpeg|webp)$/.test(lower)) return "🖼️";
  return "📄";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function RequirementsPanel({
  text,
  onTextChange,
  files,
  onFilesChange,
  onAnalyze,
  analyzing,
  requirements,
}: Props) {
  const [showParsed, setShowParsed] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const addFiles = (incoming: FileList | File[]) => {
    const list = Array.from(incoming);
    if (!list.length) return;
    setUploadError(null);

    const next = [...files];
    const seen = new Set(next.map((f) => `${f.name}:${f.size}`));
    const errors: string[] = [];

    for (const file of list) {
      if (file.size > MAX_FILE_BYTES) {
        errors.push(`"${file.name}" is larger than 5 MB.`);
        continue;
      }
      const key = `${file.name}:${file.size}`;
      if (seen.has(key)) continue;
      if (next.length >= MAX_FILES) {
        errors.push(`Maximum of ${MAX_FILES} files allowed.`);
        break;
      }
      seen.add(key);
      next.push(file);
    }

    if (errors.length) setUploadError(errors.join(" "));
    onFilesChange(next);
  };

  const removeFile = (idx: number) => {
    setUploadError(null);
    onFilesChange(files.filter((_, i) => i !== idx));
  };

  const canAnalyze = text.trim().length >= 3 || files.length > 0;

  return (
    <section className="card p-4">
      <h2 className="card-title">1 · Requirements &amp; Architecture Input</h2>
      <div className="mt-3 flex flex-wrap gap-2">
        {SAMPLE_PROMPTS.map((s) => (
          <button key={s.title} className="btn-ghost !px-2 !py-1 text-xs" onClick={() => onTextChange(s.text)}>
            <span>{s.emoji}</span> {s.title}
          </button>
        ))}
      </div>
      <textarea
        className="input mt-3 h-28 resize-y text-sm leading-relaxed"
        placeholder="Describe your system requirements or paste how you plan to split the architecture…"
        value={text}
        onChange={(e) => onTextChange(e.target.value)}
      />

      {/* File upload dropzone */}
      <div
        className={`mt-3 rounded-lg border-2 border-dashed p-3 text-center transition ${
          dragging
            ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-950/40"
            : "border-slate-300 bg-slate-50/70 hover:border-indigo-400 dark:border-slate-700 dark:bg-slate-950/60"
        }`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          addFiles(e.dataTransfer.files);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT_EXTS}
          className="hidden"
          onChange={(e) => {
            if (e.target.files) addFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <button
          type="button"
          className="btn-ghost !px-3 !py-1.5 text-xs"
          onClick={() => inputRef.current?.click()}
        >
          📎 Attach files
        </button>
        <p className="mt-1.5 text-[11px] leading-snug text-slate-600 dark:text-slate-400">
          Drop or pick up to 5 files (max 5 MB each): requirements docs (PDF, DOCX, TXT, MD),
          your own architecture JSON, or diagram images (PNG, JPG, WebP).
        </p>

        {files.length > 0 && (
          <ul className="mt-2.5 flex flex-wrap justify-center gap-1.5 text-left">
            {files.map((f, i) => (
              <li
                key={`${f.name}-${f.size}-${i}`}
                className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-indigo-200 bg-white px-2.5 py-1 text-xs shadow-sm dark:border-indigo-800 dark:bg-slate-900"
              >
                <span aria-hidden>{fileIcon(f.name)}</span>
                <span className="max-w-[140px] truncate font-semibold" title={f.name}>
                  {f.name}
                </span>
                <span className="text-[10px] text-slate-500 dark:text-slate-400">{formatBytes(f.size)}</span>
                <button
                  type="button"
                  onClick={() => removeFile(i)}
                  className="ml-0.5 font-bold text-slate-500 hover:text-red-600 dark:text-slate-400 dark:hover:text-red-400"
                  aria-label={`Remove ${f.name}`}
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        )}

        {uploadError && (
          <p className="mt-2 text-xs font-semibold text-red-600 dark:text-red-400">{uploadError}</p>
        )}
      </div>

      <button className="btn-primary mt-3 w-full" onClick={onAnalyze} disabled={analyzing || !canAnalyze}>
        {analyzing
          ? "Running agents…"
          : files.length > 0
            ? `✨ Analyze & Generate (${files.length} file${files.length === 1 ? "" : "s"})`
            : "✨ Analyze & Generate"}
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
