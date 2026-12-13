"""End-to-end tests of the 3-agent pipeline in mock mode (no network)."""

import os

os.environ["LLM_PROVIDER"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from agents.socratic_mentor import apply_guardrails  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)
SAMPLE = (
    "E-Commerce Store in Next.js. Customers browse a product catalog with filters, add items to a cart "
    "and checkout with Stripe payments. Users must log in to view order history. It must scale."
)


def test_analyze_pipeline_returns_graph_metrics_and_question():
    res = client.post("/api/analyze", json={"requirements_text": SAMPLE})
    assert res.status_code == 200
    body = res.json()
    assert body["requirements"]["logical_components"]
    assert len(body["architecture"]["nodes"]) >= 5
    assert 0 <= body["report"]["health_score"] <= 100
    assert body["report"]["smells"], "the first draft should expose at least one smell"
    msg = body["mentor_message"]
    assert msg["role"] == "mentor" and msg["content"].count("?") >= 1
    assert msg["focus_smell"] == body["report"]["smells"][0]["type"]


def test_mentor_declines_direct_answer_and_escalates_hints():
    body = client.post("/api/analyze", json={"requirements_text": SAMPLE}).json()
    history = [body["mentor_message"]]
    levels = []
    for _ in range(3):
        res = client.post("/api/chat", json={
            "architecture": body["architecture"], "report": body["report"],
            "history": history, "message": "Just give me the answer please",
        }).json()["mentor_message"]
        assert res["strategy"] == "hint"
        assert '"nodes"' not in res["content"] and "```" not in res["content"]
        levels.append(res["hint_level"])
        history += [{"role": "student", "content": "Just give me the answer please"}, res]
    assert levels == [1, 2, 3]


def test_re_evaluation_reports_delta():
    body = client.post("/api/analyze", json={"requirements_text": SAMPLE}).json()
    arch = body["architecture"]
    arch["edges"] = [e for e in arch["edges"]
                     if not (e["source"].endswith("_service") and e["target"].endswith("_service"))]
    res = client.post("/api/evaluate", json={
        "architecture": arch, "previous_report": body["report"], "history": [body["mentor_message"]],
    }).json()
    delta = {i["metric"]: i for i in res["report"]["delta"]["items"]}
    assert delta["cycle_count"]["before"] == 1 and delta["cycle_count"]["after"] == 0
    assert res["report"]["iteration"] == 2
    assert "progress" in res["mentor_message"]["content"].lower()


def test_guardrails_reject_solutions_and_keep_one_question():
    assert apply_guardrails('Here is the refactored design: {"nodes": []}') is None
    assert apply_guardrails("```tsx\nconst x = 1\n```") is None
    assert apply_guardrails("No question here.") is None
    assert apply_guardrails("Good point. Why does A import B? And what about C?") == "Good point. Why does A import B?"


def test_byok_mock_header_override_on_api():
    res_health = client.get("/api/health", headers={"X-LLM-Provider": "mock"})
    assert res_health.status_code == 200
    assert res_health.json()["llm_status"] == "mock"

    res_analyze = client.post(
        "/api/analyze",
        json={"requirements_text": SAMPLE},
        headers={"X-LLM-Provider": "mock"},
    )
    assert res_analyze.status_code == 200
    assert res_analyze.json()["llm_status"] == "mock"

    bad = client.get("/api/health", headers={"X-LLM-Provider": "groq"})
    assert bad.status_code == 400


def test_evaluate_and_chat_return_llm_status():
    body = client.post("/api/analyze", json={"requirements_text": SAMPLE}).json()
    ev = client.post("/api/evaluate", json={
        "architecture": body["architecture"],
        "previous_report": body["report"],
        "history": [body["mentor_message"]],
    })
    assert ev.status_code == 200
    ev_json = ev.json()
    assert ev_json["llm_provider"] is not None
    assert ev_json["llm_status"] == "mock"

    ch = client.post("/api/chat", json={
        "architecture": body["architecture"],
        "report": body["report"],
        "history": [body["mentor_message"]],
        "message": "Should we split the services?",
    })
    assert ch.status_code == 200
    ch_json = ch.json()
    assert ch_json["llm_provider"] is not None
    assert ch_json["llm_status"] == "mock"
