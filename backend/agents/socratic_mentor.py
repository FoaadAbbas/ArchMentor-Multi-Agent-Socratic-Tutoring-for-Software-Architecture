"""Agent 3 - Socratic Mentor.

Turns the deterministic MetricReport into ONE focused, diagnostic Socratic question at a
time.  It never hands out the refactored architecture: if the student asks for the answer
it politely declines and offers a smaller, graded hint instead.

Pedagogical design
------------------
* Focus selection   - always the highest-severity smell (cycle > god component > prop
                      drilling > low cohesion) or, if none, the least healthy node.
* Scaffolding       - questions rotate through three strategies on the same focus:
                      problem decomposition -> trade-off questioning -> edge-case probing.
* Hint ladder       - three increasingly concrete hints per smell type; never a solution.
* Guardrails        - LLM output is filtered: code blocks / graph JSON are rejected and only
                      the text up to the first question mark is kept (one question per turn).
                      Any rejected or failed LLM output falls back to deterministic templates.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.graph_engine import PASSING_HEALTH_SCORE, domain_terms
from core.llm_client import LLMClient, LLMError, get_llm_client
from models.schemas import (
    ArchitectureGraph,
    ArchNode,
    MetricReport,
    NodeMetrics,
    Smell,
    SocraticMessage,
)

logger = logging.getLogger("sage.agents.mentor")

STRATEGIES = ["decomposition", "trade_off", "edge_case"]

SYSTEM_PROMPT = """You are the Socratic Mentor agent of S.A.G.E (Socratic Architecture Guidance Engine), tutoring a software-engineering
student on React / Next.js architecture. Metrics were computed deterministically; trust them.
STRICT RULES:
1. NEVER give the direct architectural fix, never write refactored code, JSON, or a list of new
   components. Never say "you should create X".
2. Ask exactly ONE focused, diagnostic question, grounded in the exact metric values and module
   names you are given. You may precede it with at most two short sentences of acknowledgement.
3. Use the requested scaffolding strategy: decomposition (break the problem down), trade_off
   (weigh alternatives), edge_case (probe a concrete scenario), or hint (a smaller nudge).
4. If the student asks for the answer, politely decline and give the smaller hint instead.
5. Be warm, concise (max ~70 words), and use `backticks` around module names.
Return ONLY JSON: {"message": "<your text>"}"""

_ASKS_FOR_ANSWER = re.compile(
    r"(tell|give|show|send)\s+me\s+(the\s+|a\s+)?(answer|solution|fix|code|json|correct)"
    r"|what('?s| is)\s+the\s+(answer|solution|fix|right design|correct)"
    r"|(write|do|fix|solve|refactor)\s+(it|this|the code|the json)\s+for\s+me"
    r"|just\s+(do|fix|solve)\s+it|i\s+give\s+up|correct\s+answer|how\s+do\s+i\s+fix\s+it\??$",
    re.IGNORECASE,
)
_CONFUSED = re.compile(r"\b(i\s+don'?t\s+know|not\s+sure|no\s+idea|confused|idk|lost|stuck)\b", re.I)
_REMEDY_KEYWORDS: Dict[str, re.Pattern] = {
    "god_component": re.compile(r"split|extract|separat|break|smaller|decompos|single responsib|srp|own component", re.I),
    "low_cohesion": re.compile(r"split|extract|separat|move|group|single responsib|srp|rename", re.I),
    "cyclic_dependency": re.compile(r"extract|invert|interface|abstraction|shared|common|one direction|remove.*import|dependency inversion|event", re.I),
    "prop_drilling": re.compile(r"context|hook|composition|children|zustand|redux|store|provider", re.I),
    "node_health": re.compile(r"inject|invert|remove|reduce|fewer|interface|abstraction", re.I),
}
_DECLINES = [
    "I can't hand you the refactored design — working it out is where the learning happens — but let's make the step smaller.",
    "I'd rather not give you the answer directly; you're closer than you think.",
    "Giving you the solution would rob you of the insight, so here's a nudge instead.",
]
_ACKS = [
    "Interesting reasoning.",
    "Good — you're looking at the right part of the graph.",
    "That's a thoughtful observation.",
]


# --------------------------------------------------------------------------- #
# Focus model
# --------------------------------------------------------------------------- #
@dataclass
class Focus:
    kind: str                      # smell type or "node_health" / "none"
    nodes: List[str]
    smell: Optional[Smell] = None
    ctx: Dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.kind}:{'|'.join(self.nodes)}"


def _fmt(value: float) -> str:
    return f"{value:.2f}"


def _contrasting_responsibilities(node: Optional[ArchNode]) -> List[str]:
    """Pick two responsibilities that share no domain terms (to illustrate low cohesion)."""
    if node is None:
        return ["one concern", "another concern"]
    items = node.responsibilities or node.methods_or_hooks or ["its main job"]
    first = items[0]
    first_terms = domain_terms(first)
    for other in items[1:]:
        if not (domain_terms(other) & first_terms):
            return [first, other]
    return [first, items[-1] if len(items) > 1 else first]


def select_focus(arch: ArchitectureGraph, report: MetricReport) -> Focus:
    nodes = {n.id: n for n in arch.nodes}
    metrics = {m.id: m for m in report.node_metrics}
    name = lambda nid: metrics[nid].name if nid in metrics else nid  # noqa: E731

    if report.smells:
        smell = report.smells[0]
        ctx: Dict[str, str] = {}
        if smell.type in ("god_component", "low_cohesion"):
            nid = smell.nodes[0]
            m = metrics.get(nid)
            r1, r2 = _contrasting_responsibilities(nodes.get(nid))
            ctx = {
                "name": name(nid),
                "coh": _fmt(m.cohesion) if m else "?",
                "n": str(m.responsibilities_count) if m else "?",
                "ce": str(m.ce) if m else "?",
                "inst": _fmt(m.instability) if m else "?",
                "lcom": str(m.lcom) if m else "?",
                "r1": r1,
                "r2": r2,
            }
        elif smell.type == "cyclic_dependency":
            names = [name(n) for n in smell.nodes]
            ctx = {
                "path": " → ".join(f"`{n}`" for n in [*names, names[0]]),
                "a": names[0],
                "b": names[1] if len(names) > 1 else names[0],
                "len": str(len(names)),
            }
        elif smell.type == "prop_drilling":
            names = [name(n) for n in smell.nodes]
            ctx = {
                "path": " → ".join(f"`{n}`" for n in names),
                "top": names[0],
                "bottom": names[-1],
                "depth": str(len(names) - 1),
            }
        return Focus(smell.type, list(smell.nodes), smell, ctx)

    if report.node_metrics and report.health_score < PASSING_HEALTH_SCORE:
        worst: NodeMetrics = min(report.node_metrics, key=lambda m: (m.health, m.id))
        r1, r2 = _contrasting_responsibilities(nodes.get(worst.id))
        return Focus("node_health", [worst.id], None, {
            "name": worst.name, "ce": str(worst.ce), "ca": str(worst.ca),
            "inst": _fmt(worst.instability), "coh": _fmt(worst.cohesion),
            "health": f"{worst.health:.0f}", "r1": r1, "r2": r2,
        })
    return Focus("none", [], None, {"health": f"{report.health_score:.0f}"})


# --------------------------------------------------------------------------- #
# Question / hint templates (deterministic, grounded in metrics)
# --------------------------------------------------------------------------- #
QUESTIONS: Dict[str, Dict[str, str]] = {
    "god_component": {
        "decomposition": "I noticed `{name}` has low cohesion ({coh}) and carries {n} responsibilities — for example \"{r1}\" and \"{r2}\". Thinking about the Single Responsibility Principle, which of these responsibilities change for different reasons, and how could you group them?",
        "trade_off": "`{name}` depends on {ce} other modules (Ce = {ce}, I = {inst}). If you split it into smaller components, what would you gain in testability — and what new costs, such as extra props or coordination, would you have to accept?",
        "edge_case": "Imagine the team changes how \"{r2}\" works next sprint. With everything living inside `{name}`, which unrelated features could break, and how would you protect them?",
    },
    "low_cohesion": {
        "decomposition": "`{name}` has a cohesion score of {coh}: its responsibilities form {lcom} unrelated clusters (e.g. \"{r1}\" vs \"{r2}\"). If you had to describe this module's single purpose in one line, what would it be?",
        "trade_off": "Would you rather keep `{name}` as one module that is easy to find, or split it into {lcom} focused modules? What criteria would you use to decide?",
        "edge_case": "If a new developer had to fix a bug in \"{r2}\", would `{name}` be the first place they'd look — and what does that tell you about its boundaries?",
    },
    "cyclic_dependency": {
        "decomposition": "The graph shows a dependency cycle: {path}. What does each of these modules actually need from the other — data, behaviour, or just a type?",
        "trade_off": "To break the cycle {path}, you could extract the shared part into a new module or invert one of the dependencies. What trade-offs do you see between those two options here?",
        "edge_case": "Suppose you want to unit-test `{a}` in isolation. Because of its cycle with `{b}`, what would you have to load or mock — and what does that say about the direction of the dependency?",
    },
    "prop_drilling": {
        "decomposition": "Data travels through {depth} levels of props: {path}. Which of the intermediate components actually use that data, and which only pass it along?",
        "trade_off": "For the chain {path}, you could reach for React Context, a custom hook, or component composition with `children`. How would each option affect re-renders, coupling and readability?",
        "edge_case": "If `{bottom}` suddenly needs one more value from `{top}`, how many files would you have to touch today — and what does that suggest about the design?",
    },
    "node_health": {
        "decomposition": "`{name}` is currently the least healthy module (health {health}/100, Ce = {ce}, cohesion {coh}). Which of its dependencies are truly essential to its purpose?",
        "trade_off": "`{name}` has instability I = {inst} (Ca = {ca}, Ce = {ce}). Should it be a stable foundation others rely on, or a volatile leaf — and does its current position in the graph match that role?",
        "edge_case": "If one of the {ce} modules `{name}` depends on changed its interface tomorrow, how far would that change ripple through your design?",
    },
}

HINTS: Dict[str, List[str]] = {
    "god_component": [
        "Here's a smaller step: sort `{name}`'s responsibilities into groups by the domain noun each one talks about. How many groups do you end up with?",
        "Look closely at \"{r1}\" and \"{r2}\". Do they share any data or state — and if not, why do they live in the same component?",
        "Think about how a page can *compose* several small components, each owning one concern. Which concern would you pull out of `{name}` first?",
    ],
    "low_cohesion": [
        "Here's a smaller step: underline the main noun in each responsibility of `{name}`. Do they all talk about the same thing?",
        "Compare \"{r1}\" with \"{r2}\". If one of them changed, would the other need to change too?",
        "Modules with one reason to change are easier to maintain. Which responsibility of `{name}` has the *odd* reason to change?",
    ],
    "cyclic_dependency": [
        "Here's a smaller step: dependencies should ideally flow in one direction. Between `{a}` and `{b}`, which one feels more fundamental — the one others should build on?",
        "Look at what `{b}` needs from `{a}`. Could that piece live somewhere that both of them depend on, instead of in each other?",
        "Recall the Dependency Inversion Principle: both sides can depend on an abstraction rather than on each other. Where in this graph could such an abstraction sit?",
    ],
    "prop_drilling": [
        "Here's a smaller step: go through {path} and mark whether each component *reads* the prop or merely forwards it. What pattern do you notice?",
        "React offers ways for a deeply nested child to read a value without every parent forwarding it. Which mechanism have you used for app-wide values like the theme or current user?",
        "Consider whether `{bottom}` could obtain its data from a hook or context directly, or whether `{top}` could pass rendered `children` instead. Which fits this data better?",
    ],
    "node_health": [
        "Here's a smaller step: list every arrow leaving `{name}` and label why it exists. Which arrow is the hardest to justify?",
        "Compare `{name}`'s Ce ({ce}) with its Ca ({ca}). What does that ratio tell you about how many modules it relies on versus how many rely on it?",
        "Think about passing collaborators in (via props, hooks or context) instead of importing them directly. Which dependency of `{name}` would benefit most?",
    ],
}

REMEDY_FOLLOW_UPS: Dict[str, str] = {
    "god_component": "That's a promising direction. Try reflecting it in the architecture editor and click **Re-Evaluate**. Before you do — what do you predict will happen to `{name}`'s cohesion ({coh}) and its Ce ({ce})?",
    "low_cohesion": "That sounds promising. Try it in the editor and re-evaluate. Before you do — how many responsibility clusters do you expect `{name}` to have afterwards?",
    "cyclic_dependency": "That's a promising direction. Try it in the editor and re-evaluate. Before you do — which arrow in {path} do you expect to disappear or change direction?",
    "prop_drilling": "That's a promising direction. Try it in the editor and re-evaluate. Before you do — which edges in {path} do you expect to stop being `props` edges?",
    "node_health": "Promising! Try it in the editor and re-evaluate. Before you do — what do you predict will happen to `{name}`'s instability (I = {inst})?",
}

CONGRATS_QUESTIONS = [
    "Your architecture now scores {health}/100 with no high- or medium-severity smells — well done! As a final reflection: if traffic grew tenfold, which module would you expect to become the bottleneck, and why?",
    "Excellent work — {health}/100 and no critical smells. Looking back, which single refactoring improved the design the most, and what principle did it apply?",
    "Great job reaching {health}/100. If a new requirement such as real-time notifications arrived tomorrow, where in your graph would it plug in with the least disruption?",
]


# --------------------------------------------------------------------------- #
# Mentor
# --------------------------------------------------------------------------- #
class SocraticMentor:
    def __init__(self, llm: Optional[LLMClient] = None) -> None:
        self.llm = llm or get_llm_client()

    # ---------------- public entry points ---------------- #
    def open_session(self, arch: ArchitectureGraph, report: MetricReport) -> SocraticMessage:
        focus = select_focus(arch, report)
        if self._is_passing(report, focus):
            return self._congratulate(arch, report, [], prefix="")
        text = self._question(focus, "decomposition")
        intro = f"I've analysed your architecture (health {report.health_score:.0f}/100). "
        return self._finalise(arch, report, [], focus, "decomposition", intro + text, mode="open")

    def after_evaluation(
        self, arch: ArchitectureGraph, report: MetricReport, history: List[SocraticMessage]
    ) -> SocraticMessage:
        focus = select_focus(arch, report)
        prefix = self._delta_summary(report)
        if self._is_passing(report, focus):
            return self._congratulate(arch, report, history, prefix=prefix)
        strategy = self._next_strategy(focus, history)
        text = prefix + self._question(focus, strategy)
        return self._finalise(arch, report, history, focus, strategy, text, mode="re-evaluation")

    def reply(
        self,
        arch: ArchitectureGraph,
        report: MetricReport,
        history: List[SocraticMessage],
        student_message: str,
    ) -> SocraticMessage:
        focus = select_focus(arch, report)
        if focus.kind == "none":
            return self._congratulate(arch, report, history, prefix="")

        msg = student_message.strip()
        if _ASKS_FOR_ANSWER.search(msg) or _CONFUSED.search(msg) or len(msg.split()) <= 2:
            level = self._next_hint_level(focus, history)
            decline = ""
            if _ASKS_FOR_ANSWER.search(msg):
                decline = _DECLINES[self._count_mentor(history) % len(_DECLINES)] + " "
            elif _CONFUSED.search(msg):
                decline = "That's completely fine — let's break it down. "
            hint = HINTS.get(focus.kind, HINTS["node_health"])[level - 1].format(**focus.ctx)
            return self._finalise(
                arch, report, history, focus, "hint", decline + hint,
                mode="hint", hint_level=level, student_message=msg,
            )

        remedy = _REMEDY_KEYWORDS.get(focus.kind)
        if remedy and remedy.search(msg):
            text = REMEDY_FOLLOW_UPS[focus.kind].format(**focus.ctx)
            return self._finalise(
                arch, report, history, focus, "edge_case", text,
                mode="student proposed a remedy", student_message=msg,
            )

        strategy = self._next_strategy(focus, history)
        ack = _ACKS[self._count_mentor(history) % len(_ACKS)] + " "
        text = ack + self._question(focus, strategy)
        return self._finalise(
            arch, report, history, focus, strategy, text, mode="follow-up", student_message=msg,
        )

    # ---------------- helpers ---------------- #
    @staticmethod
    def _is_passing(report: MetricReport, focus: Focus) -> bool:
        serious = any(s.severity in ("high", "medium") for s in report.smells)
        return focus.kind == "none" or (report.health_score >= PASSING_HEALTH_SCORE and not serious)

    @staticmethod
    def _question(focus: Focus, strategy: str) -> str:
        templates = QUESTIONS.get(focus.kind, QUESTIONS["node_health"])
        return templates[strategy].format(**focus.ctx)

    @staticmethod
    def _count_mentor(history: List[SocraticMessage]) -> int:
        return sum(1 for m in history if m.role == "mentor")

    @staticmethod
    def _same_focus(msg: SocraticMessage, focus: Focus) -> bool:
        return msg.role == "mentor" and msg.focus_smell == focus.kind and msg.focus_nodes == focus.nodes

    def _next_strategy(self, focus: Focus, history: List[SocraticMessage]) -> str:
        asked = [
            m.strategy for m in history
            if self._same_focus(m, focus) and m.strategy in STRATEGIES
        ]
        return STRATEGIES[len(asked) % len(STRATEGIES)]

    def _next_hint_level(self, focus: Focus, history: List[SocraticMessage]) -> int:
        given = [m.hint_level for m in history if self._same_focus(m, focus) and m.strategy == "hint"]
        return min(3, (max(given) if given else 0) + 1)

    @staticmethod
    def _delta_summary(report: MetricReport) -> str:
        delta = report.delta
        if delta is None:
            return ""
        arrows = {"up": "↑", "down": "↓", "same": "→"}
        changed = [i for i in delta.items if i.improved is not None and i.direction != "same"]
        good = [i for i in changed if i.improved]
        bad = [i for i in changed if not i.improved]

        def fmt(i) -> str:
            if float(i.before).is_integer() and float(i.after).is_integer():
                digits = 0
            else:
                digits = 1 if i.metric == "health_score" else 2
            return f"{i.label} {i.before:.{digits}f} → {i.after:.{digits}f} {arrows[i.direction]}"

        parts: List[str] = []
        if delta.improved:
            parts.append("Nice progress! " + "; ".join(fmt(i) for i in good[:3]) + ".")
            if delta.resolved_smells:
                parts.append(f"You resolved: {', '.join(delta.resolved_smells[:3])}.")
        elif good or bad:
            parts.append("Mixed results this round: " + "; ".join(fmt(i) for i in (good + bad)[:3]) + ".")
        else:
            parts.append("The metrics didn't change this iteration — refactoring is iterative, so let's keep going.")
        if delta.new_smells:
            parts.append(f"Heads-up, a new smell appeared: {delta.new_smells[0]}.")
        return " ".join(parts) + " "

    def _congratulate(
        self, arch: ArchitectureGraph, report: MetricReport, history: List[SocraticMessage], prefix: str
    ) -> SocraticMessage:
        idx = sum(1 for m in history if m.strategy == "congratulate") % len(CONGRATS_QUESTIONS)
        text = prefix + CONGRATS_QUESTIONS[idx].format(health=f"{report.health_score:.0f}")
        focus = Focus("none", [], None, {"health": f"{report.health_score:.0f}"})
        return self._finalise(arch, report, history, focus, "congratulate", text, mode="congratulate")

    # ---------------- LLM rewriting with guardrails ---------------- #
    def _finalise(
        self,
        arch: ArchitectureGraph,
        report: MetricReport,
        history: List[SocraticMessage],
        focus: Focus,
        strategy: str,
        fallback_text: str,
        mode: str,
        hint_level: int = 0,
        student_message: Optional[str] = None,
    ) -> SocraticMessage:
        text = fallback_text
        if not self.llm.is_mock:
            llm_text = self._llm_message(arch, report, history, focus, strategy, fallback_text, mode, student_message)
            if llm_text:
                text = llm_text
        return SocraticMessage(
            role="mentor",
            content=text,
            strategy=strategy,
            focus_smell=focus.kind if focus.kind != "none" else None,
            focus_nodes=focus.nodes,
            hint_level=hint_level,
        )

    def _llm_message(
        self,
        arch: ArchitectureGraph,
        report: MetricReport,
        history: List[SocraticMessage],
        focus: Focus,
        strategy: str,
        reference: str,
        mode: str,
        student_message: Optional[str],
    ) -> Optional[str]:
        node_map = {n.id: n for n in arch.nodes}
        focus_nodes = [node_map[n].model_dump() for n in focus.nodes if n in node_map][:4]
        worst = sorted(report.node_metrics, key=lambda m: m.health)[:3]
        payload = {
            "mode": mode,
            "required_strategy": strategy,
            "health_score": report.health_score,
            "focus": {
                "kind": focus.kind,
                "description": focus.smell.description if focus.smell else None,
                "nodes": focus_nodes,
            },
            "worst_nodes": [m.model_dump(include={"name", "cohesion", "ca", "ce", "instability", "health"}) for m in worst],
            "top_smells": [s.description for s in report.smells[:3]],
            "delta": report.delta.model_dump() if report.delta else None,
            "reference_question": reference,
        }
        convo = "\n".join(f"{m.role.upper()}: {m.content}" for m in history[-8:])
        prompt = (
            f"Context (JSON):\n{json.dumps(payload, indent=1)}\n\n"
            f"Conversation so far:\n{convo or '(none)'}\n\n"
            + (f"Student just said: {student_message}\n\n" if student_message else "")
            + "Write the mentor's next message. Stay grounded in the reference question's metric facts."
        )
        try:
            data = self.llm.complete_json(SYSTEM_PROMPT, prompt)
            return apply_guardrails(str(data.get("message", "")))
        except (LLMError, ValueError) as exc:
            logger.warning("Mentor LLM call failed (%s); using template", exc)
            return None


_FORBIDDEN = re.compile(
    r"```|\"nodes\"\s*:|\"edges\"\s*:|here(?:'s| is) (?:the|a) (?:refactored|corrected|fixed)|the (?:solution|answer) is",
    re.IGNORECASE,
)


def apply_guardrails(text: str) -> Optional[str]:
    """Enforce pedagogical guardrails on LLM text. Returns None if the text must be rejected."""
    text = text.strip()
    if not text or _FORBIDDEN.search(text):
        return None
    q = text.find("?")
    if q == -1:
        return None
    return text[: q + 1].strip()
