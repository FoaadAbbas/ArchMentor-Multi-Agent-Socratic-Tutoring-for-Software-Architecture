"""Pydantic data contracts shared by the agents, the graph engine and the API."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

NodeType = Literal["page", "component", "hook", "context", "service", "api"]
RelationType = Literal["imports", "props", "uses_hook", "context", "api_call"]
SmellType = Literal["cyclic_dependency", "god_component", "prop_drilling", "low_cohesion"]
Severity = Literal["high", "medium", "low"]


# --------------------------------------------------------------------------- #
# Agent 1 - Requirements
# --------------------------------------------------------------------------- #
class Requirements(BaseModel):
    functional_requirements: List[str] = Field(default_factory=list)
    architecturally_significant_requirements: List[str] = Field(default_factory=list)
    logical_components: List[str] = Field(default_factory=list)
    missing_info_questions: List[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Agent 2 - Architecture graph
# --------------------------------------------------------------------------- #
class ArchNode(BaseModel):
    id: str
    name: str
    type: NodeType
    responsibilities: List[str] = Field(default_factory=list)
    methods_or_hooks: List[str] = Field(default_factory=list)
    shared_state: List[str] = Field(default_factory=list)


class ArchEdge(BaseModel):
    source: str
    target: str
    relation: RelationType


class ArchitectureGraph(BaseModel):
    nodes: List[ArchNode] = Field(default_factory=list)
    edges: List[ArchEdge] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Deterministic metrics
# --------------------------------------------------------------------------- #
class NodeMetrics(BaseModel):
    id: str
    name: str
    type: NodeType
    ca: int = Field(description="Afferent coupling (in-degree)")
    ce: int = Field(description="Efferent coupling (out-degree)")
    instability: float = Field(description="I = Ce / (Ca + Ce)")
    lcom: int = Field(description="LCOM3-style count of disconnected responsibility clusters")
    cohesion: float = Field(description="Normalised cohesion score, 0 (poor) .. 1 (high)")
    responsibilities_count: int
    in_cycle: bool = False
    is_god_component: bool = False
    health: float = Field(description="Per-node health score, 0..100")


class Smell(BaseModel):
    type: SmellType
    severity: Severity
    severity_score: float = Field(description="Numeric priority used to rank smells (higher = worse)")
    nodes: List[str] = Field(description="Node ids involved, in order (cycle / chain order)")
    description: str


class DeltaItem(BaseModel):
    metric: str
    label: str
    before: float
    after: float
    change: float
    direction: Literal["up", "down", "same"]
    improved: Optional[bool] = Field(None, description="None = neutral metric")


class NodeDelta(BaseModel):
    id: str
    name: str
    cohesion_before: float
    cohesion_after: float
    health_before: float
    health_after: float


class MetricDelta(BaseModel):
    items: List[DeltaItem] = Field(default_factory=list)
    node_changes: List[NodeDelta] = Field(default_factory=list)
    resolved_smells: List[str] = Field(default_factory=list)
    new_smells: List[str] = Field(default_factory=list)
    improved: bool = False


class MetricReport(BaseModel):
    iteration: int = 1
    health_score: float
    avg_cohesion: float
    avg_ca: float
    avg_ce: float
    avg_instability: float
    node_count: int
    edge_count: int
    cycle_count: int
    god_component_count: int
    prop_drilling_count: int
    node_metrics: List[NodeMetrics] = Field(default_factory=list)
    smells: List[Smell] = Field(default_factory=list)
    cycle_edges: List[List[str]] = Field(default_factory=list, description="[source, target] pairs on a cycle")
    warnings: List[str] = Field(default_factory=list)
    delta: Optional[MetricDelta] = None


# --------------------------------------------------------------------------- #
# Agent 3 - Socratic dialogue
# --------------------------------------------------------------------------- #
class SocraticMessage(BaseModel):
    role: Literal["mentor", "student"]
    content: str
    strategy: Optional[str] = Field(None, description="decomposition | trade_off | edge_case | hint | acknowledge | congratulate")
    focus_smell: Optional[str] = None
    focus_nodes: List[str] = Field(default_factory=list)
    hint_level: int = 0


# --------------------------------------------------------------------------- #
# API request / response envelopes
# --------------------------------------------------------------------------- #
class AnalyzeRequest(BaseModel):
    requirements_text: str = Field(min_length=3)


class AnalyzeResponse(BaseModel):
    requirements: Requirements
    architecture: ArchitectureGraph
    report: MetricReport
    mentor_message: SocraticMessage
    llm_provider: str
    llm_status: str = Field("mock", description="mock | untested | ok | failing (failing => rule-based fallback was used)")
    uploaded_files: List[str] = Field(default_factory=list)


class RequirementsResponse(BaseModel):
    requirements: Requirements


class ArchitectureRequest(BaseModel):
    requirements: Requirements


class EvaluateRequest(BaseModel):
    architecture: ArchitectureGraph
    previous_report: Optional[MetricReport] = None
    history: List[SocraticMessage] = Field(default_factory=list)


class EvaluateResponse(BaseModel):
    report: MetricReport
    mentor_message: SocraticMessage
    llm_provider: Optional[str] = None
    llm_status: Optional[str] = None


class ChatRequest(BaseModel):
    architecture: ArchitectureGraph
    report: MetricReport
    history: List[SocraticMessage] = Field(default_factory=list)
    message: str = Field(min_length=1)


class ChatResponse(BaseModel):
    mentor_message: SocraticMessage
    llm_provider: Optional[str] = None
    llm_status: Optional[str] = None
