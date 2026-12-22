<div align="center">

# 🎓 S.A.G.E: Socratic Architecture Guidance Engine

**AI-Driven, Multi-Agent Socratic Tutor for React / Next.js Software Architecture**

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Next.js](https://img.shields.io/badge/Next.js-15-black.svg)](https://nextjs.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Bridging software-design theory and applied engineering through **deterministic graph metrics** and **Socratic AI mentoring**.

</div>

---

## 📖 Overview

Students type raw requirements (or upload `.pdf`, `.docx`, `.txt`, `.md`, architecture `.json`, or diagram images) → a 3-agent pipeline proposes or parses a React/Next.js architecture graph →
a **deterministic NetworkX engine** computes Cohesion, Coupling (Ca, Ce, I) and architectural smells →
a **Socratic Mentor** asks *one* diagnostic question at a time (never the answer). The student edits the
graph, re-evaluates, and watches the **Before → After delta** improve.

```mermaid
graph TD
    User([Student]) -->|Raw requirements| A1
    subgraph S.A.G.E Backend
        A1[Agent 1: Requirements Analyst] -->|Structured requirements| A2
        A2[Agent 2: Architecture Generator] -->|JSON graph| GE
        GE[(graph_engine.py - NetworkX)] -->|MetricReport + delta| A3
        A3[Agent 3: Socratic Mentor]
    end
    A3 -->|One Socratic question| User
    User -.->|Edited graph - Re-Evaluate| GE
```

> [!IMPORTANT]
> **Metrics are never computed by the LLM.** All numbers come from `backend/core/graph_engine.py`
> and are covered by unit tests. The LLM is only used for language (parsing requirements,
> proposing a draft, phrasing questions).

---

## 🗂️ Project structure

```
backend/
  main.py                      FastAPI app (CORS enabled)
  agents/requirements_agent.py Agent 1 – Requirements Analyst
  agents/architecture_agent.py Agent 2 – Architecture Generator
  agents/socratic_mentor.py    Agent 3 – Socratic Mentor (+ guardrails)
  core/graph_engine.py         Deterministic NetworkX metrics engine
  core/llm_client.py           Gemini / OpenAI / Ollama / mock wrapper
  models/schemas.py            Pydantic models
  tests/                       pytest suites
frontend/
  app/                         Next.js App Router (layout, page, globals.css)
  components/                  GraphView (React Flow), MetricsDashboard, MentorChat, editors…
  lib/                         API client, types, sample prompts, UI helpers
```

---

## 🚀 Running locally

### Prerequisites
* Python **3.10+**
* Node.js **18.18+** (with npm)

### 1. Backend (FastAPI) — http://localhost:8000

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env   (optional)
uvicorn main:app --reload
```

Interactive API docs: http://localhost:8000/docs

### 2. Frontend (Next.js) — http://localhost:3000

```powershell
cd frontend
npm install
npm run dev
```

The frontend calls `http://localhost:8000` by default. To change that, create `frontend/.env.local` with
`NEXT_PUBLIC_API_URL=http://your-host:8000`.

### 3. Run the tests

```powershell
cd backend
python -m pytest -v
```

---

## ☁️ Deploying (free): Render + Vercel

The backend goes to **Render** and the frontend to **Vercel**; both deploy from this GitHub repo.

### 1. Backend on Render
1. Push the repository to GitHub.
2. Render dashboard → **New → Blueprint** → pick this repo. Render reads [`render.yaml`](render.yaml)
   (root dir `backend`, start command `uvicorn main:app --host 0.0.0.0 --port $PORT`, health check `/api/health`).
3. When prompted, fill in the secret variables:
   * `CORS_ORIGINS` – your Vercel URL, e.g. `https://sage-architecture.vercel.app` (you can set it after step 2 below)
   * `GEMINI_API_KEY` / `OPENAI_API_KEY` – optional; leave empty to run in mock mode
4. Check `https://<your-service>.onrender.com/api/health` → `{"status":"ok", ...}`.

### 2. Frontend on Vercel
1. Vercel dashboard → **Add New → Project** → import this repo.
2. Set **Root Directory** to `frontend` (framework is auto-detected as Next.js).
3. Add the environment variable `NEXT_PUBLIC_API_URL=https://<your-service>.onrender.com` → **Deploy**.
4. Copy the production URL into Render's `CORS_ORIGINS` (Render redeploys automatically).

> [!WARNING]
> Render's free tier sleeps after ~15 minutes without traffic; the first request then takes ~30–60 s.
> Open the app a minute before a demo. `NEXT_PUBLIC_API_URL` is baked in at build time, so redeploy
> the frontend on Vercel if you change it.

`CORS_ORIGIN_REGEX` (preset in `render.yaml` to `https://.*\.vercel\.app`) also allows Vercel preview
deployments; narrow it to e.g. `https://sage-architecture.*\.vercel\.app` if you prefer.

**Quick alternative:** run `start.bat` locally and share port 3000 through a tunnel (`cloudflared tunnel --url http://localhost:3000`
or `ngrok http 3000`). Note that the browser then calls the backend at `localhost:8000`, so this only works on your own machine
unless you tunnel the backend too and set `NEXT_PUBLIC_API_URL` accordingly.

---

## 🤖 LLM configuration (`backend/.env`)

| `LLM_PROVIDER` | Required variables | Notes |
|---|---|---|
| `auto` *(default)* | – | Uses Gemini if `GEMINI_API_KEY` is set, else OpenAI if `OPENAI_API_KEY` is set, else **mock** |
| `gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL` | Google Gemini REST API. If `GEMINI_MODEL` is retired (HTTP 404), the backend lists the models your key can use and switches to the newest stable *flash* text model |
| `openai` | `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL` | Any OpenAI-compatible endpoint |
| `ollama` | `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Local models, e.g. `llama3.1` |
| `mock` | – | No network; deterministic rule-based agents |

> [!NOTE]
> **Mock mode works out of the box.** Agent 1 uses keyword analysis, Agent 2 builds a template
> "first-draft" architecture that deliberately contains typical student flaws (a dashboard God
> Component, a service↔service cycle, a prop-drilling chain), and Agent 3 uses metric-grounded
> question templates. If a real LLM fails or returns malformed output, every agent falls back to
> this logic automatically.

**Is the LLM really being used?** Open `/api/health?probe=true` on the backend. It makes one tiny real
call and reports `llm_status` (`ok` / `failing` / `mock`), the `configured_model` vs. the `active_model`,
and the provider's `last_error`. The header badge in the UI shows the same status (amber = failing,
so you are seeing the rule-based fallback).

---

## 📊 Deterministic metrics (`core/graph_engine.py`)

| Metric | Definition |
|---|---|
| **Ca** (afferent coupling) | Number of distinct modules depending on the node (in-degree) |
| **Ce** (efferent coupling) | Number of distinct modules the node depends on (out-degree) |
| **I** (instability) | `I = Ce / (Ca + Ce)`; 0 = stable, 1 = unstable (0 for isolated nodes) |
| **LCOM3** | Connected components of the node's internal graph: responsibilities + methods/hooks, linked when they share a domain term or touch the same `shared_state` entry |
| **Cohesion** | `1 − (LCOM3 − 1)/(n − 1)` → 1.0 = one cohesive cluster, 0.0 = all unrelated |
| **Cyclic dependency** | `nx.simple_cycles` on the directed graph (high severity) |
| **God component** | > 4 responsibilities, **or** Ce ≥ 4 with cohesion < 0.5 |
| **Prop drilling** | Maximal chain of `props` edges with depth ≥ 3 |
| **Low cohesion** | Cohesion < 0.5 on a non-god node |
| **Health score** | `100·(0.45·avgCohesion + 0.25·(1 − avgCe/6) + 0.30)` minus smell penalties (cycles 15, god 12, prop drilling 8, low cohesion 3, each capped) |

Every re-evaluation returns a `delta` (before/after/change for health, cohesion, Ce, I, cycles, god
components, prop drilling, smell count), per-node cohesion changes, and resolved/new smells.

---

## 🦉 Socratic Mentor guardrails

* Focuses on the **highest-severity smell** (cycle > god component > prop drilling > low cohesion).
* Asks **one** question per turn, rotating *decomposition → trade-off → edge-case* strategies.
* When asked for the answer it **declines** and gives a hint from a 3-level ladder (never a solution).
* LLM output is filtered: code blocks or graph JSON are rejected, and only text up to the first `?` is kept.
* After a re-evaluation it acknowledges the measured improvement (e.g. `Cycles 1 → 0 ↓`) and moves on;
  it congratulates the student once health ≥ 80 and no high/medium smells remain.

---

## 🧭 Student workflow

1. Pick a sample (**🛒 E-Commerce Store** or **🎓 University Course Portal**) or write your own requirements.
2. Click **Analyze & Generate**: the graph, metrics and the mentor's first question appear.
3. Click a node (graph or list) to edit its responsibilities, add/remove edges, or edit the raw JSON.
4. Click **Re-Evaluate Architecture**: see the Before vs. After delta and the mentor's next question.

---

## 🎓 Academic context

Developed as a B.Sc. Software Engineering final project at **Ort Braude College of Engineering** by Foaad Abbas.
The metrics build on the coupling/cohesion literature in [`academic_references/`](academic_references/)
(Martin's instability metric, LCOM / LCOM3 by Hitz & Montazeri, and Socratic tutoring research).
