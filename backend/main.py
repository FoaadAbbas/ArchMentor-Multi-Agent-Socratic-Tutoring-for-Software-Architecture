"""ArchMentor FastAPI application.

Endpoints
---------
GET  /api/health        provider info
POST /api/requirements  Agent 1 only
POST /api/architecture  Agent 2 only
POST /api/analyze       full pipeline: Agent 1 -> Agent 2 -> graph engine -> Agent 3
POST /api/evaluate      re-evaluate an edited architecture (+ delta) and get the next question
POST /api/chat          continue the Socratic dialogue
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agents.architecture_agent import ArchitectureAgent
from agents.requirements_agent import RequirementsAgent
from agents.socratic_mentor import SocraticMentor
from core.graph_engine import evaluate_architecture
from core.llm_client import get_llm_client
from models.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    ArchitectureGraph,
    ArchitectureRequest,
    ChatRequest,
    ChatResponse,
    EvaluateRequest,
    EvaluateResponse,
    RequirementsResponse,
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(
    title="ArchMentor API",
    description="Multi-agent Socratic tutoring for React / Next.js software architecture.",
    version="1.0.0",
)

# CORS: exact origins (comma-separated) plus an optional regex, e.g. to accept every
# Vercel preview deployment: CORS_ORIGIN_REGEX=https://archmentor.*\.vercel\.app
_origins = [
    o.strip().rstrip("/")
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if o.strip()
]
_origin_regex = os.getenv("CORS_ORIGIN_REGEX", "").strip() or None
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_origin_regex=_origin_regex,
    allow_credentials=False,  # the API is stateless and uses no cookies
    allow_methods=["*"],
    allow_headers=["*"],
)

llm = get_llm_client()
requirements_agent = RequirementsAgent(llm)
architecture_agent = ArchitectureAgent(llm)
mentor = SocraticMentor(llm)


@app.get("/api/health")
def health(probe: bool = False) -> dict:
    """Provider info. `?probe=true` makes a tiny real LLM call so `llm_status` reflects reality."""
    info = llm.probe() if probe else llm.status_info()
    return {"status": "ok", **info}


@app.post("/api/requirements", response_model=RequirementsResponse)
def parse_requirements(req: AnalyzeRequest) -> RequirementsResponse:
    return RequirementsResponse(requirements=requirements_agent.analyze(req.requirements_text))


@app.post("/api/architecture", response_model=ArchitectureGraph)
def generate_architecture(req: ArchitectureRequest) -> ArchitectureGraph:
    return architecture_agent.generate(req.requirements)


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    requirements = requirements_agent.analyze(req.requirements_text)
    architecture = architecture_agent.generate(requirements)
    report = evaluate_architecture(architecture)
    message = mentor.open_session(architecture, report)
    return AnalyzeResponse(
        requirements=requirements,
        architecture=architecture,
        report=report,
        mentor_message=message,
        llm_provider=llm.describe(),
        llm_status=llm.status,
    )


@app.post("/api/evaluate", response_model=EvaluateResponse)
def evaluate(req: EvaluateRequest) -> EvaluateResponse:
    report = evaluate_architecture(req.architecture, previous=req.previous_report)
    if req.previous_report is None and not req.history:
        message = mentor.open_session(req.architecture, report)
    else:
        message = mentor.after_evaluation(req.architecture, report, req.history)
    return EvaluateResponse(report=report, mentor_message=message)


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    message = mentor.reply(req.architecture, req.report, req.history, req.message)
    return ChatResponse(mentor_message=message)
