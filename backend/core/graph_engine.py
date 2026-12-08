"""Deterministic graph-based metrics engine.

Every number produced here is computed with NetworkX and plain Python -- the LLM is
never consulted.  This makes the evaluation reproducible, explainable and testable.

Metrics
-------
* Coupling (Martin, 1994)
    Ca  - afferent coupling  = number of distinct modules that depend on the node (in-degree)
    Ce  - efferent coupling  = number of distinct modules the node depends on   (out-degree)
    I   - instability        = Ce / (Ca + Ce)   (0 = maximally stable, 1 = maximally unstable)
* Cohesion (LCOM3-inspired, Hitz & Montazeri, 1995)
    Each node's responsibilities and methods/hooks become vertices of an *internal* graph.
    Two vertices are linked when they share a domain term, or when both touch the same
    entry of the node's ``shared_state`` (the "attributes" of classic LCOM).  LCOM3 is the
    number of connected components; the normalised cohesion score is
        cohesion = 1 - (LCOM3 - 1) / (n - 1)        (n = number of vertices, n > 1)
    so a single connected cluster yields 1.0 and n isolated responsibilities yield 0.0.
* Architectural smells / React anti-patterns
    - cyclic dependencies         (nx.simple_cycles)
    - god components              (> 4 responsibilities, or high Ce combined with low cohesion)
    - prop-drilling risk          (chains of ``props`` edges with depth >= 3)
    - low cohesion                (cohesion < 0.5 on a node that is not already a god component)
"""

from __future__ import annotations

import itertools
import re
from statistics import mean
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import networkx as nx

from models.schemas import (
    ArchitectureGraph,
    ArchNode,
    DeltaItem,
    MetricDelta,
    MetricReport,
    NodeDelta,
    NodeMetrics,
    Smell,
)

# --------------------------------------------------------------------------- #
# Tunable thresholds (exported so tests and docs can reference them)
# --------------------------------------------------------------------------- #
GOD_MAX_RESPONSIBILITIES = 4      # strictly more than this -> god component
GOD_HIGH_CE = 4                   # Ce >= this ...
GOD_LOW_COHESION = 0.5            # ... combined with cohesion < this -> god component
LOW_COHESION_THRESHOLD = 0.5
PROP_DRILLING_DEPTH = 3           # number of consecutive `props` edges
CE_CAP = 6                        # Ce value treated as "maximally coupled" for scoring
MAX_CYCLES_REPORTED = 50
MAX_PROP_CHAINS = 25
PASSING_HEALTH_SCORE = 80.0

# Words that carry no domain meaning: generic verbs, UI/React vocabulary and stop-words.
STOP_WORDS: Set[str] = {
    # english
    "the", "and", "for", "with", "from", "into", "onto", "that", "this", "these", "those",
    "its", "all", "any", "each", "per", "via", "are", "was", "has", "have", "not", "but",
    "can", "will", "own", "new", "current", "based", "using", "when", "then", "also", "both",
    "between", "within", "across", "their", "them", "they", "our", "your", "out", "off",
    # generic verbs
    "use", "uses", "handle", "handles", "manage", "manages", "display", "displays", "render",
    "renders", "show", "shows", "get", "set", "fetch", "fetches", "load", "loads", "update",
    "updates", "create", "creates", "delete", "deletes", "remove", "removes", "add", "adds",
    "compose", "composes", "expose", "exposes", "provide", "provides", "call", "calls",
    "make", "send", "sends", "store", "stores", "keep", "keeps", "read", "write", "save",
    "process", "processes", "perform", "support", "supports", "allow", "allows", "enable",
    "track", "tracks", "run", "toggle", "submit", "init", "initialize", "build", "return",
    "list", "view", "views", "layout",
    # react / architecture vocabulary
    "component", "components", "page", "pages", "hook", "hooks", "context", "service",
    "services", "api", "endpoint", "endpoints", "handler", "handlers", "state", "data",
    "logic", "props", "prop", "provider", "module", "info", "details", "request", "response",
    "client", "server", "react", "next", "function", "method", "methods",
}

_CAMEL_SPLIT = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_WORD = re.compile(r"[a-zA-Z]+")


# --------------------------------------------------------------------------- #
# Text helpers
# --------------------------------------------------------------------------- #
def _stem(word: str) -> str:
    """Tiny, deterministic plural stemmer (products -> product, categories -> category)."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def domain_terms(text: str) -> Set[str]:
    """Extract normalised domain terms from a responsibility / method / state string."""
    spaced = _CAMEL_SPLIT.sub(" ", text)
    terms: Set[str] = set()
    for raw in _WORD.findall(spaced.lower()):
        if len(raw) <= 2 or raw in STOP_WORDS:
            continue
        stemmed = _stem(raw)
        if stemmed in STOP_WORDS:
            continue
        terms.add(stemmed)
    return terms


def _dedupe(items: Iterable[str]) -> List[str]:
    seen: Set[str] = set()
    result: List[str] = []
    for item in items:
        clean = item.strip()
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            result.append(clean)
    return result


# --------------------------------------------------------------------------- #
# Graph construction
# --------------------------------------------------------------------------- #
def build_graph(arch: ArchitectureGraph) -> Tuple[nx.DiGraph, List[str]]:
    """Build a directed dependency graph. Returns the graph and a list of warnings."""
    warnings: List[str] = []
    graph = nx.DiGraph()
    for node in arch.nodes:
        if node.id in graph:
            warnings.append(f"Duplicate node id '{node.id}' ignored (first definition kept).")
            continue
        graph.add_node(node.id, data=node)

    for edge in arch.edges:
        missing = [end for end in (edge.source, edge.target) if end not in graph]
        if missing:
            warnings.append(
                f"Edge {edge.source} -> {edge.target} references unknown node(s): {', '.join(missing)}; ignored."
            )
            continue
        if graph.has_edge(edge.source, edge.target):
            graph[edge.source][edge.target]["relations"].add(edge.relation)
        else:
            graph.add_edge(edge.source, edge.target, relations={edge.relation})
    return graph, warnings


# --------------------------------------------------------------------------- #
# Coupling
# --------------------------------------------------------------------------- #
def coupling_metrics(graph: nx.DiGraph, node_id: str) -> Tuple[int, int, float]:
    """Return (Ca, Ce, I) for a node. Self-loops are not counted as coupling."""
    ca = sum(1 for pred in graph.predecessors(node_id) if pred != node_id)
    ce = sum(1 for succ in graph.successors(node_id) if succ != node_id)
    instability = ce / (ca + ce) if (ca + ce) else 0.0
    return ca, ce, round(instability, 3)


# --------------------------------------------------------------------------- #
# Cohesion (LCOM3-style)
# --------------------------------------------------------------------------- #
def cohesion_metrics(node: ArchNode) -> Tuple[int, float]:
    """Return (LCOM3, cohesion score in [0, 1]) for a single architecture node."""
    items = _dedupe([*node.responsibilities, *node.methods_or_hooks])
    n = len(items)
    if n == 0:
        return 0, 1.0
    if n == 1:
        return 1, 1.0

    terms = [domain_terms(item) for item in items]
    internal = nx.Graph()
    internal.add_nodes_from(("m", i) for i in range(n))

    # 1) responsibilities/methods that share a domain term are related
    for i, j in itertools.combinations(range(n), 2):
        if terms[i] & terms[j]:
            internal.add_edge(("m", i), ("m", j))

    # 2) responsibilities/methods touching the same shared-state attribute are related
    for k, state in enumerate(_dedupe(node.shared_state)):
        state_terms = domain_terms(state)
        state_key = state.lower()
        internal.add_node(("s", k))
        for i in range(n):
            if (state_terms and terms[i] & state_terms) or state_key in items[i].lower():
                internal.add_edge(("m", i), ("s", k))

    lcom3 = sum(
        1 for comp in nx.connected_components(internal) if any(kind == "m" for kind, _ in comp)
    )
    cohesion = 1.0 - (lcom3 - 1) / (n - 1)
    return lcom3, round(max(0.0, min(1.0, cohesion)), 3)


# --------------------------------------------------------------------------- #
# Smells
# --------------------------------------------------------------------------- #
def _normalise_cycle(cycle: Sequence[str]) -> List[str]:
    pivot = cycle.index(min(cycle))
    return list(cycle[pivot:]) + list(cycle[:pivot])


def detect_cycles(graph: nx.DiGraph) -> List[List[str]]:
    cycles = [
        _normalise_cycle(c)
        for c in itertools.islice(nx.simple_cycles(graph), MAX_CYCLES_REPORTED)
    ]
    return sorted(cycles, key=lambda c: (len(c), c))


def cycle_edge_pairs(cycles: Iterable[Sequence[str]]) -> List[List[str]]:
    pairs: Set[Tuple[str, str]] = set()
    for cycle in cycles:
        for idx, src in enumerate(cycle):
            pairs.add((src, cycle[(idx + 1) % len(cycle)]))
    return [list(p) for p in sorted(pairs)]


def detect_prop_drilling(graph: nx.DiGraph, min_depth: int = PROP_DRILLING_DEPTH) -> List[List[str]]:
    """Find maximal chains of consecutive `props` edges whose depth (edge count) >= min_depth."""
    props = nx.DiGraph()
    props.add_edges_from(
        (u, v) for u, v, d in graph.edges(data=True) if "props" in d["relations"] and u != v
    )
    if props.number_of_edges() == 0:
        return []

    chains: List[List[str]] = []
    roots = [n for n in props.nodes if props.in_degree(n) == 0] or sorted(props.nodes)

    def walk(path: List[str]) -> None:
        if len(chains) >= MAX_PROP_CHAINS:
            return
        extended = False
        for nxt in sorted(props.successors(path[-1])):
            if nxt not in path:
                extended = True
                walk(path + [nxt])
        if not extended and len(path) - 1 >= min_depth:
            chains.append(path)

    for root in sorted(roots):
        walk([root])
    return chains


def is_god_component(responsibilities: int, ce: int, cohesion: float) -> bool:
    return responsibilities > GOD_MAX_RESPONSIBILITIES or (
        ce >= GOD_HIGH_CE and cohesion < GOD_LOW_COHESION
    )


def _severity_label(score: float) -> str:
    if score >= 2.5:
        return "high"
    if score >= 1.5:
        return "medium"
    return "low"


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def node_health(cohesion: float, ce: int, in_cycle: bool, god: bool) -> float:
    score = 50 * cohesion + 30 * (1 - min(ce, CE_CAP) / CE_CAP) + (0 if in_cycle else 20)
    if god:
        score -= 15
    return round(max(0.0, min(100.0, score)), 1)


def system_health(
    node_metrics: List[NodeMetrics], cycles: int, gods: int, props: int, low_cohesion: int
) -> float:
    if not node_metrics:
        return 0.0
    avg_cohesion = mean(m.cohesion for m in node_metrics)
    avg_ce_norm = mean(min(m.ce, CE_CAP) / CE_CAP for m in node_metrics)
    base = 100 * (0.45 * avg_cohesion + 0.25 * (1 - avg_ce_norm) + 0.30)
    penalty = (
        min(30, 15 * cycles) + min(24, 12 * gods) + min(16, 8 * props) + min(12, 3 * low_cohesion)
    )
    return round(max(0.0, min(100.0, base - penalty)), 1)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def evaluate_architecture(
    arch: ArchitectureGraph, previous: Optional[MetricReport] = None
) -> MetricReport:
    """Compute the full deterministic MetricReport (optionally with a delta vs. `previous`)."""
    graph, warnings = build_graph(arch)
    if graph.number_of_nodes() == 0:
        warnings.append("The architecture has no nodes.")

    cycles = detect_cycles(graph)
    nodes_in_cycles = {n for c in cycles for n in c}
    chains = detect_prop_drilling(graph)
    names = {nid: graph.nodes[nid]["data"].name for nid in graph.nodes}

    node_metrics: List[NodeMetrics] = []
    smells: List[Smell] = []

    for node_id in graph.nodes:
        node: ArchNode = graph.nodes[node_id]["data"]
        ca, ce, instability = coupling_metrics(graph, node_id)
        lcom3, cohesion = cohesion_metrics(node)
        resp_count = len(_dedupe(node.responsibilities))
        god = is_god_component(resp_count, ce, cohesion)
        in_cycle = node_id in nodes_in_cycles
        node_metrics.append(
            NodeMetrics(
                id=node_id,
                name=node.name,
                type=node.type,
                ca=ca,
                ce=ce,
                instability=instability,
                lcom=lcom3,
                cohesion=cohesion,
                responsibilities_count=resp_count,
                in_cycle=in_cycle,
                is_god_component=god,
                health=node_health(cohesion, ce, in_cycle, god),
            )
        )
        if god:
            reasons = []
            if resp_count > GOD_MAX_RESPONSIBILITIES:
                reasons.append(f"{resp_count} responsibilities (> {GOD_MAX_RESPONSIBILITIES})")
            if ce >= GOD_HIGH_CE and cohesion < GOD_LOW_COHESION:
                reasons.append(f"high efferent coupling (Ce={ce}) with low cohesion ({cohesion:.2f})")
            score = 2.5 + (1 - cohesion)
            smells.append(
                Smell(
                    type="god_component",
                    severity=_severity_label(score),
                    severity_score=round(score, 3),
                    nodes=[node_id],
                    description=f"'{node.name}' looks like a God Component: {' and '.join(reasons)}.",
                )
            )
        elif cohesion < LOW_COHESION_THRESHOLD and lcom3 > 1:
            score = 1.0 + (1 - cohesion)
            smells.append(
                Smell(
                    type="low_cohesion",
                    severity=_severity_label(score),
                    severity_score=round(score, 3),
                    nodes=[node_id],
                    description=(
                        f"'{node.name}' has low cohesion ({cohesion:.2f}); its responsibilities form "
                        f"{lcom3} unrelated clusters."
                    ),
                )
            )

    for cycle in cycles:
        score = 3.0 + 0.1 * len(cycle)
        path = " -> ".join(names[n] for n in [*cycle, cycle[0]])
        smells.append(
            Smell(
                type="cyclic_dependency",
                severity=_severity_label(score),
                severity_score=round(score, 3),
                nodes=cycle,
                description=f"Cyclic dependency: {path}.",
            )
        )

    for chain in chains:
        depth = len(chain) - 1
        score = 2.0 + 0.25 * (depth - PROP_DRILLING_DEPTH)
        path = " -> ".join(names[n] for n in chain)
        smells.append(
            Smell(
                type="prop_drilling",
                severity=_severity_label(score),
                severity_score=round(score, 3),
                nodes=chain,
                description=f"Prop-drilling risk (depth {depth}): {path}.",
            )
        )

    smells.sort(key=lambda s: (-s.severity_score, s.type, s.nodes))
    god_count = sum(1 for s in smells if s.type == "god_component")
    low_coh_count = sum(1 for s in smells if s.type == "low_cohesion")

    report = MetricReport(
        iteration=(previous.iteration + 1) if previous else 1,
        health_score=system_health(node_metrics, len(cycles), god_count, len(chains), low_coh_count),
        avg_cohesion=round(mean(m.cohesion for m in node_metrics), 3) if node_metrics else 0.0,
        avg_ca=round(mean(m.ca for m in node_metrics), 3) if node_metrics else 0.0,
        avg_ce=round(mean(m.ce for m in node_metrics), 3) if node_metrics else 0.0,
        avg_instability=round(mean(m.instability for m in node_metrics), 3) if node_metrics else 0.0,
        node_count=graph.number_of_nodes(),
        edge_count=graph.number_of_edges(),
        cycle_count=len(cycles),
        god_component_count=god_count,
        prop_drilling_count=len(chains),
        node_metrics=node_metrics,
        smells=smells,
        cycle_edges=cycle_edge_pairs(cycles),
        warnings=warnings,
    )
    if previous is not None:
        report.delta = compare_reports(previous, report)
    return report


# --------------------------------------------------------------------------- #
# Delta tracking
# --------------------------------------------------------------------------- #
_DELTA_METRICS: List[Tuple[str, str, Optional[bool]]] = [
    # (attribute, label, higher_is_better)  None -> neutral
    ("health_score", "Health Score", True),
    ("avg_cohesion", "Avg Cohesion", True),
    ("avg_ce", "Avg Efferent Coupling (Ce)", False),
    ("avg_instability", "Avg Instability (I)", None),
    ("cycle_count", "Cyclic Dependencies", False),
    ("god_component_count", "God Components", False),
    ("prop_drilling_count", "Prop-Drilling Chains", False),
    ("smell_count", "Total Smells", False),
    ("node_count", "Modules", None),
]


def smell_label(smell: Smell, names: Dict[str, str]) -> str:
    pretty = {
        "cyclic_dependency": "Cycle",
        "god_component": "God Component",
        "prop_drilling": "Prop Drilling",
        "low_cohesion": "Low Cohesion",
    }[smell.type]
    sep = " -> " if smell.type in ("cyclic_dependency", "prop_drilling") else ", "
    return f"{pretty}: {sep.join(names.get(n, n) for n in smell.nodes)}"


def _smell_key(smell: Smell) -> str:
    return f"{smell.type}:{'|'.join(smell.nodes)}"


def _metric_value(report: MetricReport, attr: str) -> float:
    if attr == "smell_count":
        return float(len(report.smells))
    return float(getattr(report, attr))


def compare_reports(previous: MetricReport, current: MetricReport) -> MetricDelta:
    items: List[DeltaItem] = []
    for attr, label, higher_better in _DELTA_METRICS:
        before, after = _metric_value(previous, attr), _metric_value(current, attr)
        change = round(after - before, 3)
        direction = "up" if change > 1e-9 else "down" if change < -1e-9 else "same"
        improved: Optional[bool] = None
        if higher_better is not None and direction != "same":
            improved = (direction == "up") == higher_better
        items.append(
            DeltaItem(
                metric=attr, label=label, before=before, after=after,
                change=change, direction=direction, improved=improved,
            )
        )

    prev_nodes = {m.id: m for m in previous.node_metrics}
    node_changes = [
        NodeDelta(
            id=m.id, name=m.name,
            cohesion_before=prev_nodes[m.id].cohesion, cohesion_after=m.cohesion,
            health_before=prev_nodes[m.id].health, health_after=m.health,
        )
        for m in current.node_metrics
        if m.id in prev_nodes
        and (
            abs(prev_nodes[m.id].cohesion - m.cohesion) >= 0.01
            or abs(prev_nodes[m.id].health - m.health) >= 0.5
        )
    ]

    prev_names = {m.id: m.name for m in previous.node_metrics}
    curr_names = {m.id: m.name for m in current.node_metrics}
    prev_smells = {_smell_key(s): s for s in previous.smells}
    curr_smells = {_smell_key(s): s for s in current.smells}
    resolved = [smell_label(s, prev_names) for k, s in prev_smells.items() if k not in curr_smells]
    new = [smell_label(s, curr_names) for k, s in curr_smells.items() if k not in prev_smells]

    health_change = current.health_score - previous.health_score
    improved_overall = health_change > 0.05 or (len(resolved) > len(new) and health_change >= 0)

    return MetricDelta(
        items=items,
        node_changes=node_changes,
        resolved_smells=resolved,
        new_smells=new,
        improved=improved_overall,
    )
