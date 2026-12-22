"""S.A.G.E (Socratic Architecture Guidance Engine) FastAPI application.

Endpoints
---------
GET  /api/health          provider info (?probe=true tests a real call)
POST /api/requirements    Agent 1 only
POST /api/architecture    Agent 2 only
POST /api/analyze         full pipeline: Agent 1 -> Agent 2 -> graph engine -> Agent 3
POST /api/analyze/upload  full pipeline accepting multipart requirements/architecture files
POST /api/evaluate        re-evaluate an edited architecture (+ delta) and get the next question
POST /api/chat            continue the Socratic dialogue

Optional request headers for per-session BYOK overrides:
  X-LLM-Provider, X-LLM-Api-Key, X-LLM-Model
"""

from __future__ import annotations

import logging
import os
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from agents.architecture_agent import ArchitectureAgent
from agents.requirements_agent import RequirementsAgent, summarize_from_architecture
from agents.socratic_mentor import SocraticMentor
from core.file_parser import parse_uploaded_files
from core.graph_engine import evaluate_architecture
from core.llm_client import LLMClient, LLMConfig, get_llm_client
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
    title="S.A.G.E API",
    description=(
        "S.A.G.E: Socratic Architecture Guidance Engine — multi-agent Socratic tutoring "
        "for React / Next.js software architecture."
    ),
    version="1.1.0",
)

# CORS: exact origins (comma-separated) plus an optional regex, e.g. to accept every
# Vercel preview deployment: CORS_ORIGIN_REGEX=https://sage-architecture.*\.vercel\.app
_DEFAULT_SAGE_ORIGIN = "https://sage-architecture.vercel.app"
_SAGE_ORIGIN_REGEX = r"https://sage-architecture(?:-[a-z0-9-]+)?\.vercel\.app"

_origins = [
    o.strip().rstrip("/")
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if o.strip()
]
if _DEFAULT_SAGE_ORIGIN not in _origins:
    _origins.append(_DEFAULT_SAGE_ORIGIN)

_env_origin_regex = os.getenv("CORS_ORIGIN_REGEX", "").strip()
_origin_regex = f"(?:{_env_origin_regex})|(?:{_SAGE_ORIGIN_REGEX})" if _env_origin_regex else _SAGE_ORIGIN_REGEX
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


def get_request_llm(
    x_llm_provider: Optional[str] = Header(default=None),
    x_llm_api_key: Optional[str] = Header(default=None),
    x_llm_model: Optional[str] = Header(default=None),
) -> LLMClient:
    """Return the global server LLM client, or an ephemeral per-request BYOK client."""
    if not x_llm_provider or not x_llm_provider.strip():
        return llm
    try:
        cfg = LLMConfig.from_override(x_llm_provider, x_llm_api_key, x_llm_model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return LLMClient(cfg)


@app.get("/api/health")
def health(probe: bool = False, active_llm: LLMClient = Depends(get_request_llm)) -> dict:
    """Provider info. `?probe=true` makes a tiny real LLM call so `llm_status` reflects reality."""
    info = active_llm.probe() if probe else active_llm.status_info()
    return {"status": "ok", **info}


@app.post("/api/requirements", response_model=RequirementsResponse)
def parse_requirements(
    req: AnalyzeRequest, active_llm: LLMClient = Depends(get_request_llm)
) -> RequirementsResponse:
    agent = requirements_agent if active_llm is llm else RequirementsAgent(active_llm)
    return RequirementsResponse(requirements=agent.analyze(req.requirements_text))


@app.post("/api/architecture", response_model=ArchitectureGraph)
def generate_architecture(
    req: ArchitectureRequest, active_llm: LLMClient = Depends(get_request_llm)
) -> ArchitectureGraph:
    agent = architecture_agent if active_llm is llm else ArchitectureAgent(active_llm)
    return agent.generate(req.requirements)


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze(
    req: AnalyzeRequest, active_llm: LLMClient = Depends(get_request_llm)
) -> AnalyzeResponse:
    req_agent = requirements_agent if active_llm is llm else RequirementsAgent(active_llm)
    arch_agent = architecture_agent if active_llm is llm else ArchitectureAgent(active_llm)
    mentor_agent = mentor if active_llm is llm else SocraticMentor(active_llm)

    requirements = req_agent.analyze(req.requirements_text)
    architecture = arch_agent.generate(requirements, student_notes=req.requirements_text)
    report = evaluate_architecture(architecture)
    message = mentor_agent.open_session(architecture, report)
    return AnalyzeResponse(
        requirements=requirements,
        architecture=architecture,
        report=report,
        mentor_message=message,
        llm_provider=active_llm.describe(),
        llm_status=active_llm.status,
    )


@app.post("/api/analyze/upload", response_model=AnalyzeResponse)
async def analyze_upload(
    requirements_text: str = Form(default=""),
    files: List[UploadFile] = File(default=[]),
    active_llm: LLMClient = Depends(get_request_llm),
) -> AnalyzeResponse:
    """Analyze requirements text together with uploaded docs, architecture JSON, or diagram images."""
    clean_notes = requirements_text.strip()
    if not clean_notes and not files:
        raise HTTPException(
            status_code=400,
            detail="Please enter requirements text or attach at least one file.",
        )

    raw_files = [(f.filename or "upload", await f.read()) for f in files]
    try:
        parsed = parse_uploaded_files(raw_files)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    text_parts = [p for p in (clean_notes, parsed.extracted_text) if p]
    combined_text = "\n\n".join(text_parts)
    image_tuples = [(img.mime_type, img.base64_data) for img in parsed.images]

    warnings = list(parsed.warnings)
    if image_tuples and active_llm.is_mock:
        warnings.append(
            "Image file(s) uploaded while in mock mode — connect a vision-capable LLM (e.g. Gemini) "
            "to read diagrams visually."
        )

    req_agent = requirements_agent if active_llm is llm else RequirementsAgent(active_llm)
    arch_agent = architecture_agent if active_llm is llm else ArchitectureAgent(active_llm)
    mentor_agent = mentor if active_llm is llm else SocraticMentor(active_llm)

    if combined_text or image_tuples:
        requirements = req_agent.analyze(combined_text, images=image_tuples or None)
    elif parsed.uploaded_architecture is not None:
        requirements = summarize_from_architecture(parsed.uploaded_architecture)
    else:
        raise HTTPException(
            status_code=400,
            detail="No readable requirements or architecture content found in the uploaded file(s).",
        )

    if parsed.uploaded_architecture is not None:
        architecture = parsed.uploaded_architecture
    else:
        architecture = arch_agent.generate(
            requirements,
            student_notes=combined_text or None,
            images=image_tuples or None,
        )

    report = evaluate_architecture(architecture)
    if warnings:
        report.warnings.extend(warnings)
    message = mentor_agent.open_session(architecture, report)
    return AnalyzeResponse(
        requirements=requirements,
        architecture=architecture,
        report=report,
        mentor_message=message,
        llm_provider=active_llm.describe(),
        llm_status=active_llm.status,
        uploaded_files=parsed.file_names,
    )


@app.post("/api/evaluate", response_model=EvaluateResponse)
def evaluate(
    req: EvaluateRequest, active_llm: LLMClient = Depends(get_request_llm)
) -> EvaluateResponse:
    mentor_agent = mentor if active_llm is llm else SocraticMentor(active_llm)
    report = evaluate_architecture(req.architecture, previous=req.previous_report)
    if req.previous_report is None and not req.history:
        message = mentor_agent.open_session(req.architecture, report)
    else:
        message = mentor_agent.after_evaluation(req.architecture, report, req.history)
    return EvaluateResponse(
        report=report,
        mentor_message=message,
        llm_provider=active_llm.describe(),
        llm_status=active_llm.status,
    )


@app.post("/api/chat", response_model=ChatResponse)
def chat(
    req: ChatRequest, active_llm: LLMClient = Depends(get_request_llm)
) -> ChatResponse:
    mentor_agent = mentor if active_llm is llm else SocraticMentor(active_llm)
    message = mentor_agent.reply(req.architecture, req.report, req.history, req.message)
    return ChatResponse(
        mentor_message=message,
        llm_provider=active_llm.describe(),
        llm_status=active_llm.status,
    )
