import type { NodeType, Smell } from "./types";

export type Tone = "good" | "warn" | "bad";

export function healthTone(health: number): Tone {
  if (health >= 75) return "good";
  if (health >= 50) return "warn";
  return "bad";
}

export function cohesionTone(cohesion: number): Tone {
  if (cohesion >= 0.75) return "good";
  if (cohesion >= 0.5) return "warn";
  return "bad";
}

export const TONE_TEXT: Record<Tone, string> = {
  good: "text-emerald-700 dark:text-emerald-400",
  warn: "text-amber-700 dark:text-amber-400",
  bad: "text-red-700 dark:text-red-400",
};

export const TONE_NODE: Record<Tone, string> = {
  good: "border-emerald-500 bg-emerald-50 dark:bg-emerald-950/60",
  warn: "border-amber-500 bg-amber-50 dark:bg-amber-950/60",
  bad: "border-red-500 bg-red-50 dark:bg-red-950/60",
};

export const TONE_HEX: Record<Tone, string> = {
  good: "#10b981",
  warn: "#f59e0b",
  bad: "#ef4444",
};

export const TYPE_BADGE: Record<NodeType, string> = {
  page: "bg-indigo-100 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-100",
  component: "bg-sky-100 text-sky-800 dark:bg-sky-900 dark:text-sky-100",
  hook: "bg-violet-100 text-violet-800 dark:bg-violet-900 dark:text-violet-100",
  context: "bg-fuchsia-100 text-fuchsia-800 dark:bg-fuchsia-900 dark:text-fuchsia-100",
  service: "bg-teal-100 text-teal-800 dark:bg-teal-900 dark:text-teal-100",
  api: "bg-slate-200 text-slate-800 dark:bg-slate-700 dark:text-slate-100",
};

export const SEVERITY_BADGE: Record<Smell["severity"], string> = {
  high: "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-100",
  medium: "bg-amber-100 text-amber-800 dark:bg-amber-900 dark:text-amber-100",
  low: "bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-100",
};

export const SMELL_LABEL: Record<Smell["type"], string> = {
  cyclic_dependency: "Cyclic Dependency",
  god_component: "God Component",
  prop_drilling: "Prop Drilling",
  low_cohesion: "Low Cohesion",
};

export function fmt(value: number, digits = 2): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(digits);
}
