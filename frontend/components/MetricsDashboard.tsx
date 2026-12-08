"use client";

import type { MetricReport } from "@/lib/types";
import { SEVERITY_BADGE, SMELL_LABEL, TONE_HEX, TONE_TEXT, cohesionTone, fmt, healthTone } from "@/lib/ui";

interface Props {
  report: MetricReport | null;
  history: { iteration: number; health: number }[];
  onHighlight: (ids: string[]) => void;
  highlighted: string[];
}

function Gauge({ value }: { value: number }) {
  const r = 42;
  const c = 2 * Math.PI * r;
  const tone = healthTone(value);
  return (
    <svg viewBox="0 0 100 100" className="h-28 w-28 -rotate-90">
      <circle cx="50" cy="50" r={r} strokeWidth="10" className="fill-none stroke-slate-200 dark:stroke-slate-800" />
      <circle
        cx="50"
        cy="50"
        r={r}
        strokeWidth="10"
        fill="none"
        stroke={TONE_HEX[tone]}
        strokeLinecap="round"
        strokeDasharray={c}
        strokeDashoffset={c * (1 - value / 100)}
        style={{ transition: "stroke-dashoffset 0.6s ease" }}
      />
      <text
        x="50"
        y="50"
        transform="rotate(90 50 50)"
        textAnchor="middle"
        dominantBaseline="central"
        className="fill-slate-900 text-[22px] font-extrabold dark:fill-white"
      >
        {Math.round(value)}
      </text>
    </svg>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded-lg border border-slate-200 p-2 text-center dark:border-slate-800">
      <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</div>
      <div className={`text-lg font-extrabold tabular-nums ${tone ?? ""}`}>{value}</div>
    </div>
  );
}

export default function MetricsDashboard({ report, history, onHighlight, highlighted }: Props) {
  if (!report) {
    return (
      <section className="card p-4">
        <h2 className="card-title">Metrics Dashboard</h2>
        <p className="mt-3 text-sm text-slate-600 dark:text-slate-300">
          Deterministic NetworkX metrics (Cohesion, Ca, Ce, Instability, smells) will appear here.
        </p>
      </section>
    );
  }

  const delta = report.delta;
  const sortedNodes = [...report.node_metrics].sort((a, b) => a.health - b.health);
  const isHl = (ids: string[]) => ids.length > 0 && ids.every((i) => highlighted.includes(i)) && highlighted.length === ids.length;
  const toggle = (ids: string[]) => onHighlight(isHl(ids) ? [] : ids);

  return (
    <section className="card space-y-4 p-4">
      <div className="flex items-center justify-between">
        <h2 className="card-title">Metrics Dashboard</h2>
        <span className="badge bg-indigo-100 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-100">
          Iteration {report.iteration}
        </span>
      </div>

      <div className="flex items-center gap-4">
        <Gauge value={report.health_score} />
        <div className="flex-1">
          <div className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Health score</div>
          <div className={`text-3xl font-extrabold ${TONE_TEXT[healthTone(report.health_score)]}`}>
            {report.health_score.toFixed(1)}
            <span className="text-base font-bold text-slate-500 dark:text-slate-400"> / 100</span>
          </div>
          {history.length > 1 && (
            <div className="mt-1 flex flex-wrap items-center gap-1 text-xs font-semibold text-slate-600 dark:text-slate-300">
              {history.map((h, i) => (
                <span key={h.iteration} className="flex items-center gap-1">
                  {i > 0 && <span className="opacity-60">→</span>}
                  <span className={TONE_TEXT[healthTone(h.health)]}>{Math.round(h.health)}</span>
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-cols-3 gap-2">
        <Stat label="Avg Cohesion" value={report.avg_cohesion.toFixed(2)} tone={TONE_TEXT[cohesionTone(report.avg_cohesion)]} />
        <Stat label="Avg Ce" value={report.avg_ce.toFixed(2)} />
        <Stat label="Avg I" value={report.avg_instability.toFixed(2)} />
        <Stat label="Cycles" value={String(report.cycle_count)} tone={report.cycle_count ? TONE_TEXT.bad : TONE_TEXT.good} />
        <Stat label="God Comp." value={String(report.god_component_count)} tone={report.god_component_count ? TONE_TEXT.bad : TONE_TEXT.good} />
        <Stat label="Prop Drill" value={String(report.prop_drilling_count)} tone={report.prop_drilling_count ? TONE_TEXT.warn : TONE_TEXT.good} />
      </div>

      {delta && (
        <div>
          <h3 className="mb-1 text-center text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-slate-300">
            Before vs. After · Iteration {report.iteration - 1} → {report.iteration}
          </h3>
          <table className="metric-table">
            <thead>
              <tr>
                <th className="!text-left">Metric</th>
                <th>Before</th>
                <th>After</th>
                <th>Δ</th>
              </tr>
            </thead>
            <tbody>
              {delta.items.map((d) => {
                const tone =
                  d.improved === true ? TONE_TEXT.good : d.improved === false ? TONE_TEXT.bad : "text-slate-500 dark:text-slate-400";
                const arrow = d.direction === "up" ? "↑" : d.direction === "down" ? "↓" : "→";
                return (
                  <tr key={d.metric}>
                    <td className="!text-left font-semibold">{d.label}</td>
                    <td>{fmt(d.before)}</td>
                    <td className="font-bold">{fmt(d.after)}</td>
                    <td className={`font-bold ${tone}`}>
                      {d.direction === "same" ? "—" : `${d.change > 0 ? "+" : ""}${fmt(d.change)} ${arrow}`}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {delta.node_changes.length > 0 && (
            <ul className="mt-2 space-y-0.5 text-center text-xs">
              {delta.node_changes.map((n) => (
                <li key={n.id}>
                  <span className="font-semibold">{n.name}</span> cohesion{" "}
                  <span className="tabular-nums">{n.cohesion_before.toFixed(2)}</span> →{" "}
                  <span className={`font-bold tabular-nums ${n.cohesion_after >= n.cohesion_before ? TONE_TEXT.good : TONE_TEXT.bad}`}>
                    {n.cohesion_after.toFixed(2)} {n.cohesion_after > n.cohesion_before ? "↑" : n.cohesion_after < n.cohesion_before ? "↓" : ""}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {delta.resolved_smells.length > 0 && (
            <p className={`mt-2 text-center text-xs font-semibold ${TONE_TEXT.good}`}>✓ Resolved: {delta.resolved_smells.join(" · ")}</p>
          )}
          {delta.new_smells.length > 0 && (
            <p className={`mt-1 text-center text-xs font-semibold ${TONE_TEXT.bad}`}>⚠ New: {delta.new_smells.join(" · ")}</p>
          )}
        </div>
      )}

      <div>
        <h3 className="mb-1 text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-slate-300">
          Detected smells ({report.smells.length})
        </h3>
        {report.smells.length === 0 ? (
          <p className={`text-sm font-semibold ${TONE_TEXT.good}`}>No architectural smells detected 🎉</p>
        ) : (
          <ul className="space-y-1">
            {report.smells.map((s, i) => (
              <li key={`${s.type}-${s.nodes.join("|")}-${i}`}>
                <button
                  onClick={() => toggle(s.nodes)}
                  className={`w-full rounded-lg border px-2 py-1.5 text-left text-xs transition hover:border-indigo-400 ${
                    isHl(s.nodes) ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-950" : "border-slate-200 dark:border-slate-800"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span className={`badge ${SEVERITY_BADGE[s.severity]}`}>{s.severity}</span>
                    <span className="font-bold">{SMELL_LABEL[s.type]}</span>
                  </div>
                  <div className="mt-0.5 text-slate-700 dark:text-slate-300">{s.description}</div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div>
        <h3 className="mb-1 text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-slate-300">Per-module metrics</h3>
        <div className="overflow-x-auto">
          <table className="metric-table">
            <thead>
              <tr>
                <th className="!text-left">Module</th>
                <th>Ca</th>
                <th>Ce</th>
                <th>I</th>
                <th>LCOM</th>
                <th>Coh.</th>
                <th>Health</th>
              </tr>
            </thead>
            <tbody>
              {sortedNodes.map((m) => (
                <tr
                  key={m.id}
                  onClick={() => toggle([m.id])}
                  className={`cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800 ${isHl([m.id]) ? "bg-indigo-50 dark:bg-indigo-950" : ""}`}
                >
                  <td className="max-w-[120px] truncate !text-left font-semibold" title={m.name}>
                    {m.name}
                  </td>
                  <td>{m.ca}</td>
                  <td>{m.ce}</td>
                  <td>{m.instability.toFixed(2)}</td>
                  <td>{m.lcom}</td>
                  <td className={`font-bold ${TONE_TEXT[cohesionTone(m.cohesion)]}`}>{m.cohesion.toFixed(2)}</td>
                  <td className={`font-bold ${TONE_TEXT[healthTone(m.health)]}`}>{Math.round(m.health)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {report.warnings.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-amber-700 dark:text-amber-300">
          {report.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
