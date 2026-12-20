export type NodeType = "page" | "component" | "hook" | "context" | "service" | "api";
export type RelationType = "imports" | "props" | "uses_hook" | "context" | "api_call";

export const NODE_TYPES: NodeType[] = ["page", "component", "hook", "context", "service", "api"];
export const RELATION_TYPES: RelationType[] = ["imports", "props", "uses_hook", "context", "api_call"];

export interface Requirements {
  functional_requirements: string[];
  architecturally_significant_requirements: string[];
  logical_components: string[];
  missing_info_questions: string[];
}

export interface ArchNode {
  id: string;
  name: string;
  type: NodeType;
  responsibilities: string[];
  methods_or_hooks: string[];
  shared_state: string[];
}

export interface ArchEdge {
  source: string;
  target: string;
  relation: RelationType;
}

export interface ArchitectureGraph {
  nodes: ArchNode[];
  edges: ArchEdge[];
}

export interface NodeMetrics {
  id: string;
  name: string;
  type: NodeType;
  ca: number;
  ce: number;
  instability: number;
  lcom: number;
  cohesion: number;
  responsibilities_count: number;
  in_cycle: boolean;
  is_god_component: boolean;
  health: number;
}

export interface Smell {
  type: "cyclic_dependency" | "god_component" | "prop_drilling" | "low_cohesion";
  severity: "high" | "medium" | "low";
  severity_score: number;
  nodes: string[];
  description: string;
}

export interface DeltaItem {
  metric: string;
  label: string;
  before: number;
  after: number;
  change: number;
  direction: "up" | "down" | "same";
  improved: boolean | null;
}

export interface NodeDelta {
  id: string;
  name: string;
  cohesion_before: number;
  cohesion_after: number;
  health_before: number;
  health_after: number;
}

export interface MetricDelta {
  items: DeltaItem[];
  node_changes: NodeDelta[];
  resolved_smells: string[];
  new_smells: string[];
  improved: boolean;
}

export interface MetricReport {
  iteration: number;
  health_score: number;
  avg_cohesion: number;
  avg_ca: number;
  avg_ce: number;
  avg_instability: number;
  node_count: number;
  edge_count: number;
  cycle_count: number;
  god_component_count: number;
  prop_drilling_count: number;
  node_metrics: NodeMetrics[];
  smells: Smell[];
  cycle_edges: [string, string][];
  warnings: string[];
  delta: MetricDelta | null;
}

export interface SocraticMessage {
  role: "mentor" | "student";
  content: string;
  strategy?: string | null;
  focus_smell?: string | null;
  focus_nodes?: string[];
  hint_level?: number;
}

export interface AnalyzeResponse {
  requirements: Requirements;
  architecture: ArchitectureGraph;
  report: MetricReport;
  mentor_message: SocraticMessage;
  llm_provider: string;
  llm_status: LlmStatus;
  uploaded_files?: string[];
}

export type LlmStatus = "mock" | "untested" | "ok" | "failing";

export interface TriedModel {
  model: string;
  ok: boolean;
  error?: string | null;
}

export interface HealthResponse {
  status: string;
  llm_provider: string;
  llm_status: LlmStatus;
  configured_model: string | null;
  active_model: string | null;
  last_error: string | null;
  tried_models?: TriedModel[];
  mock_mode: boolean;
}

export interface EvaluateResponse {
  report: MetricReport;
  mentor_message: SocraticMessage;
  llm_provider?: string | null;
  llm_status?: LlmStatus | null;
}

export interface ChatResponse {
  mentor_message: SocraticMessage;
  llm_provider?: string | null;
  llm_status?: LlmStatus | null;
}

export type OverrideProvider = "" | "gemini" | "groq" | "openai" | "openrouter" | "mock";

export interface LlmOverride {
  provider: OverrideProvider;
  apiKey: string;
  model: string;
}
