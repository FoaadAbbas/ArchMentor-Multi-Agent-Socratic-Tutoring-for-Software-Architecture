"""Unit tests for the deterministic graph metrics engine."""

import pytest

from core.graph_engine import (
    GOD_MAX_RESPONSIBILITIES,
    cohesion_metrics,
    compare_reports,
    detect_cycles,
    detect_prop_drilling,
    build_graph,
    domain_terms,
    evaluate_architecture,
)
from models.schemas import ArchEdge, ArchitectureGraph, ArchNode


def node(id_, type_="component", resp=None, methods=None, state=None):
    return ArchNode(
        id=id_, name=id_.title().replace("_", ""), type=type_,
        responsibilities=resp or [], methods_or_hooks=methods or [], shared_state=state or [],
    )


def edge(src, tgt, rel="imports"):
    return ArchEdge(source=src, target=tgt, relation=rel)


def metrics_by_id(report):
    return {m.id: m for m in report.node_metrics}


# --------------------------------------------------------------------------- #
# Coupling: Ca, Ce, I
# --------------------------------------------------------------------------- #
class TestCoupling:
    @pytest.fixture
    def report(self):
        #   page_a ─┐
        #   page_b ─┼─> use_cart ──> cart_service ──> api_cart
        #   page_c ─┘
        arch = ArchitectureGraph(
            nodes=[node("page_a", "page"), node("page_b", "page"), node("page_c", "page"),
                   node("use_cart", "hook"), node("cart_service", "service"), node("api_cart", "api")],
            edges=[edge("page_a", "use_cart", "uses_hook"), edge("page_b", "use_cart", "uses_hook"),
                   edge("page_c", "use_cart", "uses_hook"), edge("use_cart", "cart_service"),
                   edge("cart_service", "api_cart", "api_call")],
        )
        return evaluate_architecture(arch)

    def test_afferent_and_efferent_coupling(self, report):
        m = metrics_by_id(report)
        assert (m["use_cart"].ca, m["use_cart"].ce) == (3, 1)
        assert (m["page_a"].ca, m["page_a"].ce) == (0, 1)
        assert (m["api_cart"].ca, m["api_cart"].ce) == (1, 0)

    def test_instability_formula(self, report):
        m = metrics_by_id(report)
        assert m["use_cart"].instability == pytest.approx(1 / 4)   # Ce/(Ca+Ce) = 1/4
        assert m["page_a"].instability == pytest.approx(1.0)       # pure dependent -> unstable
        assert m["api_cart"].instability == pytest.approx(0.0)     # pure dependency -> stable
        assert m["cart_service"].instability == pytest.approx(0.5)

    def test_isolated_node_has_zero_instability(self):
        report = evaluate_architecture(ArchitectureGraph(nodes=[node("lonely")]))
        m = metrics_by_id(report)["lonely"]
        assert (m.ca, m.ce, m.instability) == (0, 0, 0.0)

    def test_parallel_edges_count_once(self):
        arch = ArchitectureGraph(
            nodes=[node("a"), node("b")],
            edges=[edge("a", "b", "imports"), edge("a", "b", "props")],
        )
        m = metrics_by_id(evaluate_architecture(arch))
        assert m["a"].ce == 1 and m["b"].ca == 1

    def test_system_averages(self, report):
        assert report.avg_ca == pytest.approx(5 / 6, abs=1e-3)
        assert report.avg_ce == pytest.approx(5 / 6, abs=1e-3)


# --------------------------------------------------------------------------- #
# Cohesion (LCOM3-style)
# --------------------------------------------------------------------------- #
class TestCohesion:
    def test_domain_terms_split_camel_case_and_drop_generic_words(self):
        assert domain_terms("useCartItems") == {"cart", "item"}
        assert domain_terms("Display the product categories") == {"product", "category"}

    def test_fully_cohesive_node_scores_one(self):
        n = node("cart", resp=["Add products to the cart", "Calculate cart totals", "Clear the cart"],
                 methods=["useCart"])
        lcom, cohesion = cohesion_metrics(n)
        assert lcom == 1
        assert cohesion == 1.0

    def test_completely_unrelated_responsibilities_score_zero(self):
        n = node("god", resp=["Authenticate user", "Render billing charts",
                              "Send marketing emails", "Translate interface language"])
        lcom, cohesion = cohesion_metrics(n)
        assert lcom == 4
        assert cohesion == 0.0

    def test_partial_cohesion_is_normalised(self):
        # two clusters: {cart, cart}  {invoice, invoice} -> LCOM3 = 2, n = 4 -> 1 - 1/3
        n = node("mixed", resp=["Calculate cart totals", "Clear the cart",
                                "Print invoice", "Email invoice copy"])
        lcom, cohesion = cohesion_metrics(n)
        assert lcom == 2
        assert cohesion == pytest.approx(1 - 1 / 3, abs=1e-3)

    def test_shared_state_connects_responsibilities(self):
        without_state = node("checkout", resp=["Validate shipping address", "Compute order tax"])
        with_state = node("checkout", resp=["Validate shipping address", "Compute order tax"],
                          state=["shippingOrder"])
        assert cohesion_metrics(without_state) == (2, 0.0)
        assert cohesion_metrics(with_state) == (1, 1.0)

    def test_single_or_empty_responsibility_is_cohesive(self):
        assert cohesion_metrics(node("x", resp=["Render logo"]))[1] == 1.0
        assert cohesion_metrics(node("y"))[1] == 1.0

    def test_low_cohesion_smell_reported(self):
        n = node("profile", resp=["Edit avatar picture", "Export tax report", "Configure theme colors"])
        report = evaluate_architecture(ArchitectureGraph(nodes=[n]))
        assert [s.type for s in report.smells] == ["low_cohesion"]


# --------------------------------------------------------------------------- #
# Cyclic dependencies
# --------------------------------------------------------------------------- #
class TestCycles:
    def test_detects_two_node_cycle(self):
        arch = ArchitectureGraph(
            nodes=[node("cart_service", "service"), node("catalog_service", "service")],
            edges=[edge("cart_service", "catalog_service"), edge("catalog_service", "cart_service")],
        )
        report = evaluate_architecture(arch)
        assert report.cycle_count == 1
        assert report.smells[0].type == "cyclic_dependency"
        assert report.smells[0].severity == "high"
        assert sorted(report.smells[0].nodes) == ["cart_service", "catalog_service"]
        assert all(metrics_by_id(report)[n].in_cycle for n in ("cart_service", "catalog_service"))
        assert sorted(map(tuple, report.cycle_edges)) == [
            ("cart_service", "catalog_service"), ("catalog_service", "cart_service")]

    def test_detects_longer_and_multiple_cycles(self):
        arch = ArchitectureGraph(
            nodes=[node(x) for x in "abcde"],
            edges=[edge("a", "b"), edge("b", "c"), edge("c", "a"),   # 3-cycle
                   edge("d", "e"), edge("e", "d")],                  # 2-cycle
        )
        cycles = detect_cycles(build_graph(arch)[0])
        assert sorted(cycles, key=len) == [["d", "e"], ["a", "b", "c"]]

    def test_acyclic_graph_has_no_cycles(self):
        arch = ArchitectureGraph(nodes=[node(x) for x in "abc"], edges=[edge("a", "b"), edge("b", "c"), edge("a", "c")])
        report = evaluate_architecture(arch)
        assert report.cycle_count == 0
        assert report.cycle_edges == []
        assert not any(s.type == "cyclic_dependency" for s in report.smells)

    def test_cycle_lowers_health(self):
        nodes = [node("a", resp=["Track orders"]), node("b", resp=["Track invoices"])]
        acyclic = evaluate_architecture(ArchitectureGraph(nodes=nodes, edges=[edge("a", "b")]))
        cyclic = evaluate_architecture(ArchitectureGraph(nodes=nodes, edges=[edge("a", "b"), edge("b", "a")]))
        assert cyclic.health_score < acyclic.health_score


# --------------------------------------------------------------------------- #
# God component
# --------------------------------------------------------------------------- #
class TestGodComponent:
    def test_more_than_four_responsibilities_is_god(self):
        resp = ["Show product highlights", "Summarize cart activity", "Handle login session timeout",
                "Render revenue analytics charts", "Send notification emails"]
        assert len(resp) > GOD_MAX_RESPONSIBILITIES
        report = evaluate_architecture(ArchitectureGraph(nodes=[node("dashboard", resp=resp)]))
        m = metrics_by_id(report)["dashboard"]
        assert m.is_god_component
        assert report.god_component_count == 1
        smell = next(s for s in report.smells if s.type == "god_component")
        assert smell.nodes == ["dashboard"] and smell.severity == "high"

    def test_exactly_four_cohesive_responsibilities_is_not_god(self):
        resp = ["Add cart line", "Remove cart line", "Calculate cart totals", "Persist cart"]
        report = evaluate_architecture(ArchitectureGraph(nodes=[node("cart", resp=resp)]))
        assert not metrics_by_id(report)["cart"].is_god_component
        assert report.god_component_count == 0

    def test_high_ce_with_low_cohesion_is_god(self):
        hub = node("hub", resp=["Authenticate user", "Render billing charts"])
        deps = [node(f"d{i}") for i in range(4)]
        arch = ArchitectureGraph(nodes=[hub, *deps], edges=[edge("hub", f"d{i}") for i in range(4)])
        m = metrics_by_id(evaluate_architecture(arch))["hub"]
        assert m.ce == 4 and m.cohesion < 0.5
        assert m.is_god_component

    def test_high_ce_with_high_cohesion_is_not_god(self):
        page = node("cart_page", "page", resp=["Render cart lines", "Render cart summary"])
        deps = [node(f"d{i}") for i in range(4)]
        arch = ArchitectureGraph(nodes=[page, *deps], edges=[edge("cart_page", f"d{i}") for i in range(4)])
        assert not metrics_by_id(evaluate_architecture(arch))["cart_page"].is_god_component


# --------------------------------------------------------------------------- #
# Prop drilling, validation & delta
# --------------------------------------------------------------------------- #
class TestPropDrillingAndDelta:
    def test_prop_chain_depth_three_is_flagged(self):
        arch = ArchitectureGraph(
            nodes=[node(x) for x in ("page", "list", "card", "button")],
            edges=[edge("page", "list", "props"), edge("list", "card", "props"), edge("card", "button", "props")],
        )
        assert detect_prop_drilling(build_graph(arch)[0]) == [["page", "list", "card", "button"]]
        assert evaluate_architecture(arch).prop_drilling_count == 1

    def test_short_prop_chain_or_non_props_edges_not_flagged(self):
        arch = ArchitectureGraph(
            nodes=[node(x) for x in ("page", "list", "card", "button")],
            edges=[edge("page", "list", "props"), edge("list", "card", "props"), edge("card", "button", "imports")],
        )
        assert evaluate_architecture(arch).prop_drilling_count == 0

    def test_unknown_edge_endpoints_are_ignored_with_warning(self):
        arch = ArchitectureGraph(nodes=[node("a")], edges=[edge("a", "ghost")])
        report = evaluate_architecture(arch)
        assert report.edge_count == 0
        assert any("ghost" in w for w in report.warnings)

    def test_delta_tracks_improvement_between_iterations(self):
        god_resp = ["Authenticate user", "Render billing charts", "Send marketing emails",
                    "Translate interface language", "Upload avatar picture"]
        before_arch = ArchitectureGraph(
            nodes=[node("dash", resp=god_resp), node("svc_a"), node("svc_b")],
            edges=[edge("dash", "svc_a"), edge("svc_a", "svc_b"), edge("svc_b", "svc_a")],
        )
        after_arch = ArchitectureGraph(
            nodes=[node("dash", resp=["Render billing charts", "Export billing report"]), node("svc_a"), node("svc_b")],
            edges=[edge("dash", "svc_a"), edge("svc_a", "svc_b")],
        )
        before = evaluate_architecture(before_arch)
        after = evaluate_architecture(after_arch, previous=before)
        assert after.iteration == 2
        assert after.delta is not None and after.delta.improved
        items = {i.metric: i for i in after.delta.items}
        assert items["cycle_count"].before == 1 and items["cycle_count"].after == 0
        assert items["cycle_count"].direction == "down" and items["cycle_count"].improved is True
        assert items["avg_cohesion"].direction == "up" and items["avg_cohesion"].improved is True
        assert items["health_score"].after > items["health_score"].before
        assert any(c.id == "dash" and c.cohesion_after > c.cohesion_before for c in after.delta.node_changes)
        assert len(after.delta.resolved_smells) == 2

    def test_compare_reports_is_neutral_for_identical_reports(self):
        arch = ArchitectureGraph(nodes=[node("a"), node("b")], edges=[edge("a", "b")])
        r = evaluate_architecture(arch)
        delta = compare_reports(r, r)
        assert all(i.direction == "same" for i in delta.items)
        assert not delta.improved and not delta.resolved_smells and not delta.new_smells
