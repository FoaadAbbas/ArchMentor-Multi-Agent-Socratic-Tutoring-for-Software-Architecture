"""Agent 2 - Architecture Generator.

Proposes an initial React / Next.js architecture as a strict JSON graph from the
structured requirements of Agent 1.  LLM output is validated and normalised; if no LLM
is configured (or its output is unusable) a deterministic template generator produces a
realistic *first-draft* architecture -- including the kind of flaws students typically
make (a dashboard "God Component", a service-to-service cycle and a prop-drilling chain),
so the Socratic loop has something meaningful to work on in demo mode.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from core.llm_client import LLMClient, LLMError, get_llm_client
from agents.requirements_agent import requirements_to_prompt
from models.schemas import ArchEdge, ArchitectureGraph, ArchNode, Requirements

logger = logging.getLogger("sage.agents.architecture")

SYSTEM_PROMPT = """You are the Architecture Generator agent of S.A.G.E (Socratic Architecture Guidance Engine). From structured
requirements, propose an initial React / Next.js (App Router) front-end architecture as a JSON
graph. Return ONLY a JSON object of the form:
{
  "nodes": [ { "id": "snake_case_unique_id",
               "name": "DisplayName",
               "type": "page" | "component" | "hook" | "context" | "service" | "api",
               "responsibilities": ["short phrase", ...],
               "methods_or_hooks": ["functionOrHookName", ...],
               "shared_state": ["stateVariableName", ...] } ],
  "edges": [ { "source": "node_id", "target": "node_id",
               "relation": "imports" | "props" | "uses_hook" | "context" | "api_call" } ]
}
Rules: an edge means "source depends on target". Use 8-16 nodes. Pages use hooks/components,
hooks use services or contexts, services call api routes. Each node should list 2-4 concrete
responsibilities (unless a realistic busy component naturally accumulates more) using domain
words (e.g. "Calculate cart totals"), because cohesion is computed from shared domain terms.
This is a realistic first draft with natural trade-offs for a student to refine, not a perfect design."""

_TYPE_ALIASES = {
    "page": "page", "route": "page", "screen": "page", "layout": "page",
    "component": "component", "ui": "component", "widget": "component",
    "hook": "hook", "custom_hook": "hook",
    "context": "context", "provider": "context", "store": "context",
    "service": "service", "util": "service", "lib": "service",
    "api": "api", "route_handler": "api", "endpoint": "api",
}
_RELATION_ALIASES = {
    "imports": "imports", "import": "imports", "depends_on": "imports", "uses": "imports",
    "props": "props", "prop": "props", "passes_props": "props", "renders": "props",
    "uses_hook": "uses_hook", "hook": "uses_hook", "calls_hook": "uses_hook",
    "context": "context", "consumes_context": "context", "uses_context": "context",
    "api_call": "api_call", "api": "api_call", "calls": "api_call", "fetch": "api_call",
}


class ArchitectureAgent:
    def __init__(self, llm: Optional[LLMClient] = None) -> None:
        self.llm = llm or get_llm_client()

    def generate(
        self,
        reqs: Requirements,
        student_notes: Optional[str] = None,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> ArchitectureGraph:
        if not self.llm.is_mock:
            try:
                user_prompt = f"Structured requirements:\n{requirements_to_prompt(reqs)}"
                if (student_notes and student_notes.strip()) or images:
                    if student_notes and student_notes.strip():
                        user_prompt += f"\n\nStudent input / uploaded files:\n{student_notes.strip()}"
                    user_prompt += (
                        "\n\nIf the student already proposed specific modules, layers, or splits in their "
                        "notes or attached diagram, faithfully model THEIR proposed architecture into the "
                        "JSON graph (preserving any flaws/trade-offs so the metrics engine can evaluate their design)."
                    )
                data = self.llm.complete_json(SYSTEM_PROMPT, user_prompt, images=images)
                arch = coerce_architecture(data)
                if len(arch.nodes) >= 3:
                    return arch
                logger.warning("LLM architecture too small; using template generator")
            except (LLMError, ValueError) as exc:
                logger.warning("Architecture LLM call failed (%s); using template generator", exc)
        return template_architecture(reqs)


# --------------------------------------------------------------------------- #
# LLM output normalisation
# --------------------------------------------------------------------------- #
def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "node"


def _str_list(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def coerce_architecture(data: Dict[str, Any]) -> ArchitectureGraph:
    """Validate and repair a loosely-structured architecture dict."""
    nodes: List[ArchNode] = []
    seen: Dict[str, str] = {}
    for raw in data.get("nodes") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or raw.get("id") or "").strip()
        if not name:
            continue
        node_id = _slug(str(raw.get("id") or name))
        base, suffix = node_id, 2
        while node_id in seen.values():
            node_id = f"{base}_{suffix}"
            suffix += 1
        seen[str(raw.get("id") or name)] = node_id
        seen[name] = node_id
        node_type = _TYPE_ALIASES.get(_slug(str(raw.get("type", "component"))), "component")
        nodes.append(
            ArchNode(
                id=node_id,
                name=name,
                type=node_type,  # type: ignore[arg-type]
                responsibilities=_str_list(raw.get("responsibilities")),
                methods_or_hooks=_str_list(raw.get("methods_or_hooks") or raw.get("methods")),
                shared_state=_str_list(raw.get("shared_state")),
            )
        )

    valid_ids = {n.id for n in nodes}

    def resolve(ref: Any) -> Optional[str]:
        ref = str(ref or "").strip()
        candidate = seen.get(ref) or _slug(ref)
        return candidate if candidate in valid_ids else None

    edges: List[ArchEdge] = []
    seen_edges = set()
    for raw in data.get("edges") or []:
        if not isinstance(raw, dict):
            continue
        src, tgt = resolve(raw.get("source")), resolve(raw.get("target"))
        relation = _RELATION_ALIASES.get(_slug(str(raw.get("relation", "imports"))), "imports")
        if not src or not tgt or (src, tgt, relation) in seen_edges:
            continue
        seen_edges.add((src, tgt, relation))
        edges.append(ArchEdge(source=src, target=tgt, relation=relation))  # type: ignore[arg-type]
    return ArchitectureGraph(nodes=nodes, edges=edges)


# --------------------------------------------------------------------------- #
# Deterministic template generator (mock mode / fallback)
# --------------------------------------------------------------------------- #
def _words(pascal: str) -> List[str]:
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", pascal)] or [pascal.lower()]


def template_architecture(reqs: Requirements) -> ArchitectureGraph:
    comps = [c for c in reqs.logical_components if c]
    asr_text = " ".join(reqs.architecturally_significant_requirements).lower()
    has_auth = "Auth" in comps or "auth" in asr_text
    domains = [c for c in comps if c not in ("Auth",)][:4]
    for filler in ("Profile", "Notifications"):
        if len(domains) >= 2:
            break
        if filler not in domains:
            domains.append(filler)

    nodes: List[ArchNode] = []
    edges: List[ArchEdge] = []

    def node(id_: str, name: str, type_: str, resp: List[str], methods: List[str], state: List[str]) -> None:
        nodes.append(ArchNode(id=id_, name=name, type=type_, responsibilities=resp,  # type: ignore[arg-type]
                              methods_or_hooks=methods, shared_state=state))

    def edge(src: str, tgt: str, rel: str) -> None:
        edges.append(ArchEdge(source=src, target=tgt, relation=rel))  # type: ignore[arg-type]

    node("root_layout", "RootLayout", "page",
         ["Wrap every route in the navigation shell", "Mount global navigation providers"],
         ["NavigationBar"], [])

    if has_auth:
        node("auth_context", "AuthContext", "context",
             ["Hold the auth session", "Expose auth login and logout"],
             ["useAuth", "loginUser", "logoutUser"], ["authSession", "authUser"])
        node("auth_service", "authService", "service",
             ["Exchange credentials for an auth token", "Refresh the auth token"],
             ["signIn", "refreshToken"], ["authToken"])
        node("api_auth", "/api/auth", "api",
             ["Verify auth credentials", "Issue auth session cookies"],
             ["POST /api/auth/login", "POST /api/auth/logout"], [])
        edge("root_layout", "auth_context", "context")
        edge("auth_context", "auth_service", "imports")
        edge("auth_service", "api_auth", "api_call")

    for dom in domains:
        words = _words(dom)
        prose = " ".join(words)
        slug = "_".join(words)
        camel = words[0] + "".join(w.capitalize() for w in words[1:])
        pascal = "".join(w.capitalize() for w in words)
        node(f"{slug}_page", f"{pascal}Page", "page",
             [f"Render the {prose} screen", f"Arrange {prose} widgets"],
             [f"use{pascal}"], [])
        node(f"use_{slug}", f"use{pascal}", "hook",
             [f"Manage {prose} UI status", f"Expose {prose} actions to pages"],
             [f"use{pascal}", f"refresh{pascal}"], [f"{camel}Status"])
        node(f"{slug}_service", f"{camel}Service", "service",
             [f"Call the {prose} REST endpoints", f"Map {prose} DTOs to view models"],
             [f"get{pascal}", f"save{pascal}"], [])
        node(f"api_{slug}", f"/api/{slug.replace('_', '-')}", "api",
             [f"Serve {prose} records", f"Validate {prose} payloads"],
             [f"GET /api/{slug}", f"POST /api/{slug}"], [])
        edge(f"{slug}_page", f"use_{slug}", "uses_hook")
        edge(f"use_{slug}", f"{slug}_service", "imports")
        edge(f"{slug}_service", f"api_{slug}", "api_call")

    first, second = _words(domains[0]), _words(domains[1])
    p0, p1 = " ".join(first), " ".join(second)
    s0, s1 = "_".join(first), "_".join(second)
    P0, P1 = "".join(w.capitalize() for w in first), "".join(w.capitalize() for w in second)

    # Seeded flaw 1 -- a dashboard God Component aggregating unrelated concerns.
    god_resp = [
        f"Show {p0} highlights",
        f"Summarize {p1} activity",
        "Handle login session timeout",
        "Render revenue analytics charts",
        "Send notification emails",
    ]
    god_methods = [f"use{P0}", f"use{P1}", "drawCharts", "sendEmail"]
    if len(domains) > 2:
        p2 = " ".join(_words(domains[2]))
        god_resp.append(f"Edit {p2} preferences")
    if has_auth:
        god_methods.append("useAuth")
    node("main_dashboard", "MainDashboard", "component", god_resp, god_methods,
         ["dashboardFilters", "chartSeries"])
    node("dashboard_page", "DashboardPage", "page",
         ["Render the dashboard screen", "Guard the dashboard route"], ["MainDashboard"], [])
    edge("dashboard_page", "main_dashboard", "imports")
    edge("main_dashboard", f"use_{s0}", "uses_hook")
    edge("main_dashboard", f"use_{s1}", "uses_hook")
    if len(domains) > 2:
        edge("main_dashboard", f"use_{'_'.join(_words(domains[2]))}", "uses_hook")
    if has_auth:
        edge("main_dashboard", "auth_context", "context")

    # Seeded flaw 2 -- two services importing each other (cyclic dependency).
    edge(f"{s0}_service", f"{s1}_service", "imports")
    edge(f"{s1}_service", f"{s0}_service", "imports")

    # Seeded flaw 3 -- a props chain page -> list -> card -> actions (prop drilling).
    node(f"{s0}_list", f"{P0}List", "component",
         [f"Lay out the {p0} grid", f"Paginate {p0} entries"], [f"{P0}Card"], [])
    node(f"{s0}_card", f"{P0}Card", "component",
         [f"Present a single {p0} entry", f"Format {p0} entry metadata"], [f"{P0}Actions"], [])
    node(f"{s0}_actions", f"{P0}Actions", "component",
         [f"Trigger {p0} quick actions", f"Disable {p0} actions for guests"],
         [f"on{P0}Action"], ["currentUser"])
    edge(f"{s0}_page", f"{s0}_list", "props")
    edge(f"{s0}_list", f"{s0}_card", "props")
    edge(f"{s0}_card", f"{s0}_actions", "props")

    return ArchitectureGraph(nodes=nodes, edges=edges)
