"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import ArchitectureEditor from "@/components/ArchitectureEditor";
import GraphView from "@/components/GraphView";
import Header from "@/components/Header";
import MentorChat from "@/components/MentorChat";
import MetricsDashboard from "@/components/MetricsDashboard";
import NodeEditModal from "@/components/NodeEditModal";
import RequirementsPanel from "@/components/RequirementsPanel";
import { api } from "@/lib/api";
import { SAMPLE_PROMPTS } from "@/lib/samples";
import type { ArchitectureGraph, ArchNode, LlmStatus, MetricReport, Requirements, SocraticMessage } from "@/lib/types";

export default function Workspace() {
  const [dark, setDark] = useState(false);
  const [provider, setProvider] = useState<string | null>(null);
  const [llmStatus, setLlmStatus] = useState<LlmStatus | null>(null);
  const [llmError, setLlmError] = useState<string | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);

  const [reqText, setReqText] = useState(SAMPLE_PROMPTS[0].text);
  const [requirements, setRequirements] = useState<Requirements | null>(null);
  const [architecture, setArchitecture] = useState<ArchitectureGraph | null>(null);
  const [report, setReport] = useState<MetricReport | null>(null);
  const [history, setHistory] = useState<{ iteration: number; health: number }[]>([]);
  const [messages, setMessages] = useState<SocraticMessage[]>([]);
  const [session, setSession] = useState(0);

  const [analyzing, setAnalyzing] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [sending, setSending] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState<string[]>([]);
  const [modal, setModal] = useState<{ open: boolean; node: ArchNode | null }>({ open: false, node: null });

  useEffect(() => {
    setDark(document.documentElement.classList.contains("dark"));
    api
      .health()
      .then((h) => {
        setProvider(h.llm_provider);
        setLlmStatus(h.llm_status);
        setLlmError(h.last_error);
        setBackendOnline(true);
      })
      .catch(() => setBackendOnline(false));
  }, []);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("archmentor-theme", next ? "dark" : "light");
  };

  const run = async (fn: () => Promise<void>, setBusy: (b: boolean) => void) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setBackendOnline(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const analyze = () =>
    run(async () => {
      const res = await api.analyze(reqText);
      setRequirements(res.requirements);
      setArchitecture(res.architecture);
      setReport(res.report);
      setHistory([{ iteration: res.report.iteration, health: res.report.health_score }]);
      setMessages([res.mentor_message]);
      setProvider(res.llm_provider);
      setLlmStatus(res.llm_status);
      if (res.llm_status === "failing") {
        api.health().then((h) => setLlmError(h.last_error)).catch(() => undefined);
      } else {
        setLlmError(null);
      }
      setHighlighted(res.mentor_message.focus_nodes ?? []);
      setDirty(false);
      setSession((s) => s + 1);
    }, setAnalyzing);

  const reEvaluate = (arch: ArchitectureGraph) =>
    run(async () => {
      const res = await api.evaluate(arch, report, messages);
      setArchitecture(arch);
      setReport(res.report);
      setHistory((h) => [...h, { iteration: res.report.iteration, health: res.report.health_score }]);
      setMessages((m) => [...m, res.mentor_message]);
      setHighlighted(res.mentor_message.focus_nodes ?? []);
      setDirty(false);
    }, setEvaluating);

  const send = (text: string) => {
    if (!architecture || !report) return;
    const studentMsg: SocraticMessage = { role: "student", content: text };
    const prior = messages;
    setMessages([...prior, studentMsg]);
    run(async () => {
      const res = await api.chat(architecture, report, prior, text);
      setMessages((m) => [...m, res.mentor_message]);
    }, setSending);
  };

  const updateArchitecture = useCallback((arch: ArchitectureGraph) => {
    setArchitecture(arch);
    setDirty(true);
  }, []);

  const openNode = (id: string | null) => {
    if (!architecture) return;
    setModal({ open: true, node: id ? architecture.nodes.find((n) => n.id === id) ?? null : null });
  };

  const saveNode = (node: ArchNode) => {
    if (!architecture) return;
    const exists = architecture.nodes.some((n) => n.id === node.id);
    updateArchitecture({
      ...architecture,
      nodes: exists ? architecture.nodes.map((n) => (n.id === node.id ? node : n)) : [...architecture.nodes, node],
    });
    setModal({ open: false, node: null });
  };

  const deleteNode = (id: string) => {
    if (!architecture) return;
    updateArchitecture({
      nodes: architecture.nodes.filter((n) => n.id !== id),
      edges: architecture.edges.filter((e) => e.source !== id && e.target !== id),
    });
    setModal({ open: false, node: null });
  };

  const existingIds = useMemo(() => architecture?.nodes.map((n) => n.id) ?? [], [architecture]);

  return (
    <div className="flex min-h-screen flex-col xl:h-screen">
      <Header
        dark={dark}
        onToggleTheme={toggleTheme}
        provider={provider}
        llmStatus={llmStatus}
        lastError={llmError}
        backendOnline={backendOnline}
      />

      {error && (
        <div className="flex items-start justify-between gap-3 border-b border-red-300 bg-red-50 px-4 py-2 text-sm font-semibold text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
          <span className="whitespace-pre-wrap">⚠ {error}</span>
          <button onClick={() => setError(null)} aria-label="Dismiss error">
            ✕
          </button>
        </div>
      )}

      <main className="grid flex-1 grid-cols-1 gap-3 p-3 xl:min-h-0 xl:grid-cols-[minmax(320px,22%)_1fr_minmax(360px,27%)]">
        {/* Left: requirements & editor */}
        <div className="flex flex-col gap-3 xl:min-h-0 xl:overflow-y-auto xl:pr-1 scroll-thin">
          <RequirementsPanel
            text={reqText}
            onTextChange={setReqText}
            onAnalyze={analyze}
            analyzing={analyzing}
            requirements={requirements}
          />
          {architecture && (
            <ArchitectureEditor
              architecture={architecture}
              dirty={dirty}
              evaluating={evaluating}
              onChange={updateArchitecture}
              onEditNode={openNode}
              onReEvaluate={reEvaluate}
            />
          )}
        </div>

        {/* Center: graph */}
        <section className="card relative flex h-[640px] flex-col overflow-hidden xl:h-auto xl:min-h-0">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2 dark:border-slate-800">
            <h2 className="card-title">Architecture Graph</h2>
            <div className="flex flex-wrap items-center gap-3 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
              <span className="flex items-center gap-1">
                <span className="h-3 w-3 rounded border-2 border-emerald-500" /> healthy
              </span>
              <span className="flex items-center gap-1">
                <span className="h-3 w-3 rounded border-2 border-amber-500" /> at risk
              </span>
              <span className="flex items-center gap-1">
                <span className="h-3 w-3 rounded border-2 border-red-500" /> poor
              </span>
              <span className="flex items-center gap-1">
                <span className="w-5 border-t-2 border-dashed border-red-500" /> cycle
              </span>
              <span className="flex items-center gap-1">
                <span className="w-5 border-t-2 border-dotted border-orange-500" /> prop drilling
              </span>
              {highlighted.length > 0 && (
                <button className="text-indigo-600 underline dark:text-indigo-400" onClick={() => setHighlighted([])}>
                  clear highlight
                </button>
              )}
            </div>
          </div>
          <div className="min-h-0 flex-1">
            <GraphView
              key={session}
              architecture={architecture}
              report={report}
              highlighted={highlighted}
              onNodeClick={openNode}
              dark={dark}
            />
          </div>
        </section>

        {/* Right: metrics + mentor */}
        <div className="flex flex-col gap-3 xl:min-h-0">
          <div className="xl:min-h-0 xl:flex-1 xl:overflow-y-auto xl:pr-1 scroll-thin">
            <MetricsDashboard report={report} history={history} onHighlight={setHighlighted} highlighted={highlighted} />
          </div>
          <div className="flex h-[440px] min-h-0 flex-col xl:h-[46%]">
            <MentorChat messages={messages} onSend={send} sending={sending} enabled={!!report} />
          </div>
        </div>
      </main>

      <NodeEditModal
        open={modal.open}
        initial={modal.node}
        existingIds={existingIds}
        onSave={saveNode}
        onDelete={deleteNode}
        onClose={() => setModal({ open: false, node: null })}
      />
    </div>
  );
}
