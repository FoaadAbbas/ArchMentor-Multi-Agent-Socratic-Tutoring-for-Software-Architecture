"""Agent 1 - Requirements Analyst.

Turns raw natural-language requirements into a structured ``Requirements`` object.
Uses the configured LLM when available and a deterministic keyword analyser otherwise
(or whenever the LLM fails / returns malformed output).
"""

from __future__ import annotations

import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from core.llm_client import LLMClient, LLMError, get_llm_client
from models.schemas import ArchitectureGraph, Requirements

logger = logging.getLogger("sage.agents.requirements")

SYSTEM_PROMPT = """You are the Requirements Analyst agent of S.A.G.E (Socratic Architecture Guidance Engine), a tutoring system for
React / Next.js software architecture. Parse the student's raw requirements into JSON with
exactly these keys:
  "functional_requirements": list of concise core features (strings),
  "architecturally_significant_requirements": list of quality attributes / constraints
      (scalability, modularity, authentication, performance, SEO, accessibility, ...),
  "logical_components": list of 3-7 candidate domain modules, as short PascalCase nouns
      (e.g. "Catalog", "Cart", "Checkout"),
  "missing_info_questions": up to 3 brief clarifying questions about critical missing details
      (empty list if nothing critical is missing).
Return ONLY the JSON object."""

# Quality-attribute keyword map: regex -> label
_ASR_RULES: List[Tuple[str, str]] = [
    (r"scal|concurren|traffic|thousands|millions", "Scalability under concurrent load"),
    (r"auth|login|log in|sign[- ]?in|sign[- ]?up|role|permission|secure|security", "Security: authentication & role-based authorization"),
    (r"fast|perform|latency|speed|quick", "Performance: fast page loads (SSR/SSG, caching)"),
    (r"modular|maintain|extensib|reusab|clean", "Modularity & maintainability"),
    (r"real[- ]?time|live|instant|websocket|notification", "Real-time updates / notifications"),
    (r"mobile|responsive|device", "Responsive, mobile-first UI"),
    (r"seo|search engine", "SEO-friendly rendering"),
    (r"accessib|a11y|wcag", "Accessibility (WCAG)"),
    (r"payment|checkout|stripe|credit card|pay", "Payment security & PCI-compliant integration"),
    (r"offline|pwa", "Offline support"),
    (r"i18n|language|locali[sz]", "Internationalisation"),
    (r"privacy|gdpr|personal data", "Data privacy compliance"),
]

# Domain keyword map: regex -> logical component
_COMPONENT_RULES: List[Tuple[str, str]] = [
    (r"product|(?<!course )catalog|item listing", "Catalog"),
    (r"\bsearch|filter", "Search"),
    (r"cart|basket", "Cart"),
    (r"checkout|payment|pay\b", "Checkout"),
    (r"\border", "Orders"),
    (r"review|rating", "Reviews"),
    (r"inventory|stock", "Inventory"),
    (r"course", "Courses"),
    (r"enrol", "Enrollment"),
    (r"assignment|homework|submission", "Assignments"),
    (r"grade|gradebook|score", "Grades"),
    (r"schedule|calendar|timetable", "Schedule"),
    (r"message|chat|forum|discussion", "Messaging"),
    (r"notif|alert|email", "Notifications"),
    (r"auth|login|log in|sign[- ]?in|sign[- ]?up|register", "Auth"),
    (r"profile|account|user settings", "Profile"),
    (r"admin|instructor dashboard|back[- ]?office|manage users", "Admin"),
    (r"analytic|report|dashboard|statistic", "Analytics"),
    (r"booking|reservation|appointment", "Booking"),
    (r"blog|post|article", "Content"),
]

_FEATURE_VERBS = re.compile(
    r"\b(can|should|must|will|able to|allow|lets?|need|needs|want|wants|view|browse|add|"
    r"submit|manage|track|pay|create|see|search|filter|enrol|register|upload|download|receive)\b",
    re.IGNORECASE,
)


class RequirementsAgent:
    def __init__(self, llm: Optional[LLMClient] = None) -> None:
        self.llm = llm or get_llm_client()

    # ------------------------------------------------------------------ #
    def analyze(self, text: str, images: Optional[List[Tuple[str, str]]] = None) -> Requirements:
        if not self.llm.is_mock:
            try:
                user_prompt = (
                    f"Student requirements:\n{text}"
                    if text.strip()
                    else "Analyze the attached requirements/architecture image(s) and extract structured requirements."
                )
                data = self.llm.complete_json(SYSTEM_PROMPT, user_prompt, images=images)
                reqs = self._coerce(data)
                if reqs.functional_requirements and reqs.logical_components:
                    return reqs
                logger.warning("LLM requirements output incomplete; using rule-based analyser")
            except (LLMError, ValueError) as exc:
                logger.warning("Requirements LLM call failed (%s); using rule-based analyser", exc)
        return self.rule_based(text or "Uploaded architecture diagram")

    # ------------------------------------------------------------------ #
    @staticmethod
    def _coerce(data: Dict) -> Requirements:
        def as_list(key: str) -> List[str]:
            value = data.get(key) or []
            if isinstance(value, str):
                value = [value]
            return [str(v).strip() for v in value if str(v).strip()]

        return Requirements(
            functional_requirements=as_list("functional_requirements"),
            architecturally_significant_requirements=as_list("architecturally_significant_requirements"),
            logical_components=[_pascal(c) for c in as_list("logical_components")][:7],
            missing_info_questions=as_list("missing_info_questions")[:3],
        )

    @staticmethod
    def rule_based(text: str) -> Requirements:
        lowered = text.lower()

        # Functional requirements: bullet lines / sentences that describe a capability
        fragments = [
            frag.strip(" -*•\t").strip()
            for frag in re.split(r"[\n\r]+|(?<=[.!?;])\s+", text)
        ]
        features = []
        for frag in fragments:
            if len(frag.split()) < 3:
                continue
            if _FEATURE_VERBS.search(frag) or len(fragments) <= 3:
                sentence = frag.rstrip(".;")
                features.append(sentence[0].upper() + sentence[1:])
        if not features and text.strip():
            features = [text.strip()[:160]]

        asrs = [label for pattern, label in _ASR_RULES if re.search(pattern, lowered)]
        if not any("Modularity" in a for a in asrs):
            asrs.append("Modularity & maintainability")

        components: List[str] = []
        for pattern, name in _COMPONENT_RULES:
            if re.search(pattern, lowered) and name not in components:
                components.append(name)
        if not components:
            components = ["Core", "Profile"]
        components = components[:7]

        questions: List[str] = []
        if not re.search(r"auth|login|sign|role|user|student|customer|admin", lowered):
            questions.append("Who are the users of the system, and do they need authentication or roles?")
        if not re.search(r"database|api|backend|server|store|persist|cms|supabase|firebase|postgres", lowered):
            questions.append("Where does the data come from (REST/GraphQL API, CMS, database) and who owns it?")
        if not re.search(r"scal|users|concurren|traffic|load", lowered):
            questions.append("Roughly how many concurrent users should the system support?")
        if len(text.split()) < 25:
            questions.append("Could you describe the main user journeys step by step?")

        return Requirements(
            functional_requirements=features[:10],
            architecturally_significant_requirements=asrs,
            logical_components=components,
            missing_info_questions=questions[:3],
        )


def _pascal(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text)
    return "".join(w[:1].upper() + w[1:] for w in words) or "Module"


def summarize_from_architecture(arch: ArchitectureGraph) -> Requirements:
    """Derive a Requirements summary when a student uploads only an architecture JSON."""
    components: List[str] = []
    for n in arch.nodes:
        label = _pascal(n.name)
        if label not in components:
            components.append(label)
        if len(components) >= 7:
            break

    features: List[str] = []
    for n in arch.nodes:
        for r in n.responsibilities:
            clean = r.strip()
            if clean and clean not in features:
                features.append(clean)
            if len(features) >= 10:
                break
        if len(features) >= 10:
            break

    if not features:
        features = [f"Uploaded architecture with {len(arch.nodes)} modules and {len(arch.edges)} edges"]

    return Requirements(
        functional_requirements=features,
        architecturally_significant_requirements=["Modularity & maintainability"],
        logical_components=components or ["Core"],
        missing_info_questions=[],
    )


def requirements_to_prompt(reqs: Requirements) -> str:
    return json.dumps(reqs.model_dump(), indent=2)
