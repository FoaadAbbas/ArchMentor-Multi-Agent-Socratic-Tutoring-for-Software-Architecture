"use client";

import { memo, useEffect, useMemo, useRef } from "react";
import ReactFlow, {
  Background,
  BackgroundVariant,
  Controls,
  Edge,
  Handle,
  MarkerType,
  MiniMap,
  Node,
  NodeProps,
  Position,
  useEdgesState,
  useNodesState,
} from "reactflow";

import type { ArchitectureGraph, ArchNode, MetricReport, NodeMetrics, NodeType } from "@/lib/types";
import { TONE_HEX, TONE_NODE, TYPE_BADGE, fmt, healthTone } from "@/lib/ui";

interface NodeData {
  node: ArchNode;
  metrics?: NodeMetrics;
  highlighted: boolean;
  dimmed: boolean;
}

const LAYER: Record<NodeType, number> = { page: 0, component: 1, context: 2, hook: 2, service: 3, api: 4 };
const X_GAP = 240;
const Y_GAP = 180;

/** Layered layout: one row per node type, ordered by the barycentre of each node's parents. */
function layeredLayout(arch: ArchitectureGraph): Record<string, { x: number; y: number }> {
  const rows: Record<number, ArchNode[]> = {};
  arch.nodes.forEach((n) => {
    (rows[LAYER[n.type] ?? 1] ||= []).push(n);
  });
  const parents: Record<string, string[]> = {};
  arch.edges.forEach((e) => (parents[e.target] ||= []).push(e.source));

  const positions: Record<string, { x: number; y: number }> = {};
  const order: Record<string, number> = {};
  Object.keys(rows)
    .map(Number)
    .sort((a, b) => a - b)
    .forEach((layer, rowIdx) => {
      const row = rows[layer];
      const bary = (n: ArchNode) => {
        const ps = (parents[n.id] || []).filter((p) => p in order);
        return ps.length ? ps.reduce((s, p) => s + order[p], 0) / ps.length : Number.MAX_SAFE_INTEGER;
      };
      const sorted = rowIdx === 0 ? row : [...row].sort((a, b) => bary(a) - bary(b));
      const offset = -((sorted.length - 1) * X_GAP) / 2;
      sorted.forEach((n, i) => {
        order[n.id] = i - (sorted.length - 1) / 2;
        positions[n.id] = { x: offset + i * X_GAP, y: rowIdx * Y_GAP };
      });
    });
  return positions;
}

const ArchNodeCard = memo(function ArchNodeCard({ data }: NodeProps<NodeData>) {
  const { node, metrics, highlighted, dimmed } = data;
  const tone = metrics ? healthTone(metrics.health) : "warn";
  return (
    <div
      className={[
        "w-[200px] rounded-xl border-2 px-3 py-2 text-left shadow-sm transition",
        TONE_NODE[tone],
        highlighted ? "ring-4 ring-indigo-400 dark:ring-indigo-500" : "",
        dimmed ? "opacity-40" : "",
      ].join(" ")}
    >
      <Handle type="target" position={Position.Top} className="!h-2 !w-2 !bg-slate-400" />
      <div className="flex items-center justify-between gap-1">
        <span className={`badge ${TYPE_BADGE[node.type]}`}>{node.type}</span>
        <div className="flex gap-1">
          {metrics?.is_god_component && <span className="badge bg-red-600 text-white">God</span>}
          {metrics?.in_cycle && <span className="badge bg-red-600 text-white">Cycle</span>}
        </div>
      </div>
      <div className="mt-1 truncate text-sm font-bold text-slate-900 dark:text-white" title={node.name}>
        {node.name}
      </div>
      {metrics && (
        <div className="mt-1 grid grid-cols-4 gap-1 text-center text-[10px] leading-tight text-slate-700 dark:text-slate-200">
          <div>
            <div className="font-semibold opacity-70">Coh</div>
            <div className="font-bold tabular-nums">{metrics.cohesion.toFixed(2)}</div>
          </div>
          <div>
            <div className="font-semibold opacity-70">Ca</div>
            <div className="font-bold tabular-nums">{metrics.ca}</div>
          </div>
          <div>
            <div className="font-semibold opacity-70">Ce</div>
            <div className="font-bold tabular-nums">{metrics.ce}</div>
          </div>
          <div>
            <div className="font-semibold opacity-70">I</div>
            <div className="font-bold tabular-nums">{fmt(metrics.instability)}</div>
          </div>
        </div>
      )}
      <Handle type="source" position={Position.Bottom} className="!h-2 !w-2 !bg-slate-400" />
    </div>
  );
});

const nodeTypes = { arch: ArchNodeCard };

interface Props {
  architecture: ArchitectureGraph | null;
  report: MetricReport | null;
  highlighted: string[];
  layoutVersion: number;
  onNodeClick: (id: string) => void;
  onConnectEdge: (source: string, target: string) => void;
  onEdgeClick: (edgeIndex: number) => void;
  dark: boolean;
}

export default function GraphView({
  architecture,
  report,
  highlighted,
  layoutVersion,
  onNodeClick,
  onConnectEdge,
  onEdgeClick,
  dark,
}: Props) {
  const [nodes, setNodes, onNodesChange] = useNodesState<NodeData>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const dragged = useRef<Record<string, { x: number; y: number }>>({});
  const lastLayoutVersion = useRef<number>(layoutVersion);

  useEffect(() => {
    if (lastLayoutVersion.current !== layoutVersion) {
      dragged.current = {};
      lastLayoutVersion.current = layoutVersion;
    }
  }, [layoutVersion]);

  const metricsById = useMemo(
    () => Object.fromEntries((report?.node_metrics || []).map((m) => [m.id, m])),
    [report],
  );

  useEffect(() => {
    if (!architecture) {
      setNodes([]);
      setEdges([]);
      return;
    }
    const layout = layeredLayout(architecture);
    const hl = new Set(highlighted);
    const cycleEdges = new Set((report?.cycle_edges || []).map(([s, t]) => `${s}->${t}`));
    const drillEdges = new Set<string>();
    report?.smells
      .filter((s) => s.type === "prop_drilling")
      .forEach((s) => s.nodes.slice(1).forEach((t, i) => drillEdges.add(`${s.nodes[i]}->${t}`)));

    setNodes(
      architecture.nodes.map<Node<NodeData>>((n) => ({
        id: n.id,
        type: "arch",
        position: dragged.current[n.id] || layout[n.id] || { x: 0, y: 0 },
        data: {
          node: n,
          metrics: metricsById[n.id],
          highlighted: hl.has(n.id),
          dimmed: hl.size > 0 && !hl.has(n.id),
        },
      })),
    );

    const neutral = dark ? "#94a3b8" : "#64748b";
    setEdges(
      architecture.edges.map<Edge<{ edgeIndex: number }>>((e, i) => {
        const key = `${e.source}->${e.target}`;
        const isCycle = cycleEdges.has(key);
        const isDrill = !isCycle && drillEdges.has(key) && e.relation === "props";
        const color = isCycle ? "#ef4444" : isDrill ? "#f97316" : neutral;
        return {
          id: `${key}-${e.relation}-${i}`,
          source: e.source,
          target: e.target,
          label: e.relation,
          animated: isCycle,
          interactionWidth: 20,
          data: { edgeIndex: i },
          style: {
            stroke: color,
            strokeWidth: isCycle || isDrill ? 2.5 : 1.4,
            strokeDasharray: isCycle ? "6 4" : isDrill ? "2 3" : undefined,
          },
          markerEnd: { type: MarkerType.ArrowClosed, color, width: 18, height: 18 },
          zIndex: isCycle ? 10 : 0,
        };
      }),
    );
  }, [architecture, report, highlighted, layoutVersion, metricsById, dark, setNodes, setEdges]);

  if (!architecture) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 p-8 text-center">
        <div className="text-5xl">🏗️</div>
        <p className="max-w-sm text-base font-semibold text-slate-700 dark:text-slate-200">
          Enter requirements and click <span className="text-indigo-600 dark:text-indigo-400">Analyze &amp; Generate</span>{" "}
          to see your architecture graph here.
        </p>
      </div>
    );
  }

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onNodeDragStop={(_, n) => {
        dragged.current[n.id] = n.position;
      }}
      onNodeClick={(_, n) => onNodeClick(n.id)}
      onEdgeClick={(_, e) => {
        const idx = (e.data as { edgeIndex?: number } | undefined)?.edgeIndex;
        if (typeof idx === "number") onEdgeClick(idx);
      }}
      onConnect={(conn) => {
        if (conn.source && conn.target && conn.source !== conn.target) {
          onConnectEdge(conn.source, conn.target);
        }
      }}
      fitView
      fitViewOptions={{ padding: 0.15 }}
      minZoom={0.15}
      proOptions={{ hideAttribution: false }}
    >
      <Background variant={BackgroundVariant.Dots} gap={18} size={1} color={dark ? "#334155" : "#cbd5e1"} />
      <MiniMap
        pannable
        zoomable
        nodeColor={(n) => TONE_HEX[healthTone((n.data as NodeData).metrics?.health ?? 60)]}
        maskColor={dark ? "rgba(2,6,23,0.6)" : "rgba(241,245,249,0.6)"}
      />
      <Controls />
    </ReactFlow>
  );
}
