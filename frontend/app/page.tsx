"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import ArchitectureEditor from "@/components/ArchitectureEditor";
import EdgeEditModal from "@/components/EdgeEditModal";
import GraphView from "@/components/GraphView";
import Header from "@/components/Header";
import LlmSettingsModal from "@/components/LlmSettingsModal";
import MentorChat from "@/components/MentorChat";
import MetricsDashboard from "@/components/MetricsDashboard";
import NodeEditModal from "@/components/NodeEditModal";
import RequirementsPanel from "@/components/RequirementsPanel";
import { api } from "@/lib/api";
import { SAMPLE_PROMPTS } from "@/lib/samples";
import type {
  ArchEdge,
  ArchitectureGraph,
  ArchNode,
  HealthResponse,
  LlmStatus,
  MetricReport,
  Requirements,
  SocraticMessage,
} from "@/lib/types";

const SESSION_KEY = "archmentor-session-v1";
const MAX_UNDO = 20;

type MobileTab = "setup" | "graph" | "metrics" | "mentor";

interface SavedSession {
  reqText: string;
  requirements: Requirements | null;
  architecture: ArchitectureGraph | null;
  report: MetricReport | null;
  history: { iteration: number; health: number }[];
  messages: SocraticMessage[];
}

export default function Workspace() {
  const [dark, setDark] = useState(false);
  const [healthInfo, setHealthInfo] = useState<HealthResponse | null>(null);
  const [provider, setProvider] = useState<string | null>(null);
  const [llmStatus, setLlmStatus] = useState<LlmStatus | null>(null);
  const [llmError, setLlmError] = useState<string | null>(null);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [llmModalOpen, setLlmModalOpen] = useState(false);
  const [probing, setProbing] = useState(false);

  const [reqText, setReqText] = useState(SAMPLE_PROMPTS[0].text);
  const [files, setFiles] = useState<File[]>([]);
  const [requirements, setRequirements] = useState<Requirements | null>(null);
  const [architecture, setArchitecture] = useState<ArchitectureGraph | null>(null);
  const [report, setReport] = useState<MetricReport | null>(null);
  const [history, setHistory] = useState<{ iteration: number; health: number }[]>([]);
  const [messages, setMessages] = useState<SocraticMessage[]>([]);
  const [undoStack, setUndoStack] = useState<ArchitectureGraph[]>([]);
  const [session, setSession] = useState(0);
  const [layoutVersion, setLayoutVersion] = useState(0);
  const [hydrated, setHydrated] = useState(false);
  const [mobileTab, setMobileTab] = useState<MobileTab>("setup");

  const [analyzing, setAnalyzing] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [sending, setSending] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState<string[]>([]);
  const [modal, setModal] = useState<{ open: boolean; node: ArchNode | null }>({ open: false, node: null });
  const [edgeModal, setEdgeModal] = useState<{ open: boolean; index: number | null }>({ open: false, index: null });

  const applyHealth = useCallback((h: HealthResponse) => {
    setHealthInfo(h);
    setProvider(h.llm_provider);
    setLlmStatus(h.llm_status);
    setLlmError(h.last_error);
    setBackendOnline(true);
  }, []);

  const refreshHealth = useCallback(async (probe = false) => {
    if (probe) setProbing(true);
    try {
      const h = probe ? await api.probe() : await api.health();
      applyHealth(h);
    } catch (e) {
      setBackendOnline(false);
      if (probe) setError((e as Error).message);
    } finally {
      if (probe) setProbing(false);
    }
  }, [applyHealth]);

  useEffect(() => {
    setDark(document.documentElement.classList.contains("dark"));
    try {
      const raw = localStorage.getItem(SESSION_KEY);
      if (raw) {
        const saved = JSON.parse(raw) as Partial<SavedSession>;
        if (typeof saved.reqText === "string") setReqText(saved.reqText);
        if (saved.requirements) setRequirements(saved.requirements);
        if (saved.architecture) setArchitecture(saved.architecture);
        if (saved.report) setReport(saved.report);
        if (Array.isArray(saved.history)) setHistory(saved.history);
        if (Array.isArray(saved.messages)) setMessages(saved.messages);
      }
    } catch {
      /* ignore corrupt saved session */
    }
    setHydrated(true);
    refreshHealth(false);
  }, [refreshHealth]);

  useEffect(() => {
    if (!hydrated) return;
    try {
      const payload: SavedSession = { reqText, requirements, architecture, report, history, messages };
      localStorage.setItem(SESSION_KEY, JSON.stringify(payload));
    } catch {
      /* ignore quota errors */
    }
  }, [hydrated, reqText, requirements, architecture, report, history, messages]);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("archmentor-theme", next ? "dark" : "light");
  };

  const syncLlmFromReply = (nextProvider?: string | null, nextStatus?: LlmStatus | null) => {
    if (nextProvider) setProvider(nextProvider);
    if (nextStatus) {
      setLlmStatus(nextStatus);
      if (nextStatus === "failing") {
        api.health().then(applyHealth).catch(() => undefined);
      } else {
        setLlmError(null);
      }
    }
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
      const res = files.length > 0 ? await api.analyzeWithFiles(reqText, files) : await api.analyze(reqText);
      setRequirements(res.requirements);
      setArchitecture(res.architecture);
      setReport(res.report);
      setHistory([{ iteration: res.report.iteration, health: res.report.health_score }]);
      setMessages([res.mentor_message]);
      setUndoStack([]);
      syncLlmFromReply(res.llm_provider, res.llm_status);
      setHighlighted(res.mentor_message.focus_nodes ?? []);
      setDirty(false);
      setSession((s) => s + 1);
      setMobileTab("graph");
    }, setAnalyzing);

  const reEvaluate = (arch: ArchitectureGraph) =>
    run(async () => {
      const res = await api.evaluate(arch, report, messages);
      setArchitecture(arch);
      setReport(res.report);
      setHistory((h) => [...h, { iteration: res.report.iteration, health: res.report.health_score }]);
      setMessages((m) => [...m, res.mentor_message]);
      syncLlmFromReply(res.llm_provider, res.llm_status);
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
      syncLlmFromReply(res.llm_provider, res.llm_status);
    }, setSending);
  };

  const updateArchitecture = useCallback((arch: ArchitectureGraph) => {
    setArchitecture((prev) => {
      if (prev) setUndoStack((stack) => [...stack.slice(-(MAX_UNDO - 1)), prev]);
      return arch;
    });
    setDirty(true);
  }, []);

  const undo = () => {
    if (undoStack.length === 0) return;
    const previous = undoStack[undoStack.length - 1];
    setUndoStack((stack) => stack.slice(0, -1));
    setArchitecture(previous);
    setDirty(true);
  };

  const exportJson = () => {
    if (!architecture) return;
    const blob = new Blob([JSON.stringify(architecture, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "sage-architecture.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  const resetSession = () => {
    setFiles([]);
    setRequirements(null);
    setArchitecture(null);
    setReport(null);
    setHistory([]);
    setMessages([]);
    setUndoStack([]);
    setHighlighted([]);
    setDirty(false);
    setError(null);
    setMobileTab("setup");
    try {
      localStorage.removeItem(SESSION_KEY);
    } catch {
      /* ignore */
    }
  };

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

  const connectEdge = (source: string, target: string) => {
    if (!architecture) return;
    const existingIdx = architecture.edges.findIndex(
      (e) => e.source === source && e.target === target && e.relation === "imports",
    );
    if (existingIdx !== -1) {
      setEdgeModal({ open: true, index: existingIdx });
      return;
    }
    const nextIdx = architecture.edges.length;
    updateArchitecture({
      ...architecture,
      edges: [...architecture.edges, { source, target, relation: "imports" }],
    });
    setEdgeModal({ open: true, index: nextIdx });
  };

  const saveEdge = (updated: ArchEdge) => {
    if (!architecture || edgeModal.index === null) return;
    updateArchitecture({
      ...architecture,
      edges: architecture.edges.map((e, i) => (i === edgeModal.index ? updated : e)),
    });
    setEdgeModal({ open: false, index: null });
  };

  const deleteEdge = () => {
    if (!architecture || edgeModal.index === null) return;
    updateArchitecture({
      ...architecture,
      edges: architecture.edges.filter((_, i) => i !== edgeModal.index),
    });
    setEdgeModal({ open: false, index: null });
  };

  const existingIds = useMemo(() => architecture?.nodes.map((n) => n.id) ?? [], [architecture]);
  const activeEdge =
    edgeModal.open && edgeModal.index !== null && architecture ? architecture.edges[edgeModal.index] ?? null : null;
  const nameOf = (id: string) => architecture?.nodes.find((n) => n.id === id)?.name ?? id;

  return (
    <div className="flex min-h-screen flex-col xl:h-screen">
      <Header
        dark={dark}
        onToggleTheme={toggleTheme}
        provider={provider}
        llmStatus={llmStatus}
        lastError={llmError}
        backendOnline={backendOnline}
        onOpenLlmSettings={() => {
          setLlmModalOpen(true);
          refreshHealth(false);
        }}
      />

      {error && (
        <div className="flex items-start justify-between gap-3 border-b border-red-300 bg-red-50 px-4 py-2 text-sm font-semibold text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
          <span className="whitespace-pre-wrap">⚠ {error}</span>
          <button onClick={() => setError(null)} aria-label="Dismiss error">
            ✕
          </button>
        </div>
      )}

      {/* Mobile / tablet tab bar (hidden on xl desktop where all 3 columns fit side by side) */}
      <nav className="sticky top-0 z-30 grid grid-cols-4 border-b border-slate-200 bg-white text-xs font-bold xl:hidden dark:border-slate-800 dark:bg-slate-900">
        {(
          [
            { id: "setup", label: "Setup" },
            { id: "graph", label: "Graph" },
            { id: "metrics", label: "Metrics", badge: report ? report.smells.length : null },
            { id: "mentor", label: "Mentor", badge: messages.length || null },
          ] as { id: MobileTab; label: string; badge?: number | null }[]
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setMobileTab(t.id)}
            className={`flex items-center justify-center gap-1.5 border-b-2 py-2.5 transition ${
              mobileTab === t.id
                ? "border-indigo-600 text-indigo-600 dark:border-indigo-400 dark:text-indigo-400"
                : "border-transparent text-slate-600 dark:text-slate-400"
            }`}
          >
            <span>{t.label}</span>
            {t.badge !== null && t.badge !== undefined && t.badge > 0 && (
              <span className="rounded-full bg-indigo-100 px-1.5 py-0.2 text-[10px] text-indigo-800 dark:bg-indigo-900 dark:text-indigo-100">
                {t.badge}
              </span>
            )}
          </button>
        ))}
      </nav>

      <main className="grid flex-1 grid-cols-1 gap-3 p-3 xl:min-h-0 xl:grid-cols-[minmax(320px,22%)_1fr_minmax(360px,27%)]">
        {/* Left: requirements & editor */}
        <div
          className={`flex-col gap-3 xl:flex xl:min-h-0 xl:overflow-y-auto xl:pr-1 scroll-thin ${
            mobileTab === "setup" ? "flex" : "hidden"
          }`}
        >
          <RequirementsPanel
            text={reqText}
            onTextChange={setReqText}
            files={files}
            onFilesChange={setFiles}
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
        <section
          className={`card relative flex h-[70vh] min-h-[460px] flex-col overflow-hidden xl:flex xl:h-auto xl:min-h-0 ${
            mobileTab === "graph" ? "flex" : "hidden"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2 dark:border-slate-800">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="card-title">Architecture Graph</h2>
              {architecture && (
                <div className="flex flex-wrap items-center gap-1">
                  <button
                    type="button"
                    className="btn-ghost !px-2 !py-0.5 text-[11px]"
                    onClick={undo}
                    disabled={undoStack.length === 0}
                    title="Undo last graph edit"
                  >
                    ↶ Undo
                  </button>
                  <button
                    type="button"
                    className="btn-ghost !px-2 !py-0.5 text-[11px]"
                    onClick={() => setLayoutVersion((v) => v + 1)}
                    title="Reset node positions to layered layout"
                  >
                    ⊞ Auto-layout
                  </button>
                  <button
                    type="button"
                    className="btn-ghost !px-2 !py-0.5 text-[11px]"
                    onClick={exportJson}
                    title="Download architecture JSON"
                  >
                    ⤓ Export JSON
                  </button>
                  <button
                    type="button"
                    className="btn-ghost !px-2 !py-0.5 text-[11px] text-red-600 dark:text-red-400"
                    onClick={resetSession}
                    title="Clear current session"
                  >
                    ↺ Reset
                  </button>
                </div>
              )}
            </div>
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
              layoutVersion={layoutVersion}
              onNodeClick={openNode}
              onConnectEdge={connectEdge}
              onEdgeClick={(idx) => setEdgeModal({ open: true, index: idx })}
              dark={dark}
            />
          </div>
        </section>

        {/* Right: metrics + mentor */}
        <div
          className={`flex-col gap-3 xl:flex xl:min-h-0 ${
            mobileTab === "metrics" || mobileTab === "mentor" ? "flex" : "hidden"
          }`}
        >
          <div
            className={`xl:block xl:min-h-0 xl:flex-1 xl:overflow-y-auto xl:pr-1 scroll-thin ${
              mobileTab === "metrics" ? "block" : "hidden"
            }`}
          >
            <MetricsDashboard report={report} history={history} onHighlight={setHighlighted} highlighted={highlighted} />
          </div>
          <div
            className={`h-[70vh] min-h-[380px] flex-col xl:flex xl:h-[46%] ${
              mobileTab === "mentor" ? "flex" : "hidden"
            }`}
          >
            <MentorChat
              messages={messages}
              onSend={send}
              sending={sending}
              enabled={!!report}
              dirty={dirty}
              onReEvaluate={architecture ? () => reEvaluate(architecture) : undefined}
            />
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

      <EdgeEditModal
        open={edgeModal.open && !!activeEdge}
        edge={activeEdge}
        sourceName={activeEdge ? nameOf(activeEdge.source) : ""}
        targetName={activeEdge ? nameOf(activeEdge.target) : ""}
        onSave={saveEdge}
        onDelete={deleteEdge}
        onClose={() => setEdgeModal({ open: false, index: null })}
      />

      <LlmSettingsModal
        open={llmModalOpen}
        health={healthInfo}
        backendOnline={backendOnline}
        probing={probing}
        onProbe={() => refreshHealth(true)}
        onOverrideSaved={() => refreshHealth(true)}
        onClose={() => setLlmModalOpen(false)}
      />
    </div>
  );
}
