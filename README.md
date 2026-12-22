# Agentic AI-Powered Vehicle Digital Twin Platform

A real-time vehicle digital twin enhanced with a LangGraph multi-agent intelligence layer. The existing simulator, FastAPI service, WebSocket telemetry and React dashboard are extended with specialist agents that monitor fleet health, investigate abnormal readings, prioritize maintenance and prepare human-reviewed service drafts.

## Agentic AI features

1. **Vehicle Monitoring Agent** — evaluates live telemetry and vehicle-health thresholds.
2. **Diagnostic Reasoning Agent** — correlates abnormal sensor signals and generates possible causes with evidence.
3. **Predictive Maintenance Agent** — prioritizes issues and drafts maintenance recommendations.
4. **Fleet Optimization Agent** — ranks vehicle risk and identifies the highest-priority vehicle.
5. **AI Supervisor Agent** — coordinates the workflow and produces a fleet decision brief; optionally uses a Groq/OpenAI-compatible LLM.

The workflow is orchestrated with LangGraph. Without an API key, deterministic analysis and a rule-based supervisor remain available. The optional LLM is used for explanations, not safety-critical sensor interpretation.

## Stack

- React, Vite, Recharts
- Python, FastAPI, Pydantic, WebSockets
- LangGraph multi-agent orchestration
- Optional Groq / OpenAI-compatible chat-completions API
- Docker Compose and existing AWS-ready infrastructure

## Run locally

Backend (from repository root):

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --port 8000
```

Frontend (second terminal):

```bash
cd frontend
npm install
npm run dev
```

Open the Vite URL (normally http://localhost:5173) and API docs at http://localhost:8000/docs. Start the existing simulator in a third terminal using `python simulator/simulator.py`.

## Optional LLM

Set these environment variables in the backend environment. Do not commit real API keys.

```env
LLM_API_KEY=your_api_key
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.3-70b-versatile
```

Without a key, the multi-agent workflow still runs using deterministic telemetry rules.

## Agentic API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/agentic/status` | Agent readiness and LLM configuration |
| POST | `/api/agentic/analyze` | Run the five-agent fleet workflow |
| POST | `/api/agentic/chat` | Ask a fleet question grounded in the latest analysis |
| GET | `/api/agentic/tickets` | List maintenance approval drafts |
| POST | `/api/agentic/tickets` | Create a maintenance draft |
| POST | `/api/agentic/tickets/{ticket_id}/approve` | Record manager approval |

Example:

```bash
curl -X POST http://localhost:8000/api/agentic/analyze
```

## Safety and limitations

- Agents do not send commands to steering, brakes, throttle, battery management or other vehicle-control systems.
- Maintenance recommendations are advisory and require qualified human review.
- Demo thresholds must be calibrated against manufacturer specifications before real-world use.
- Maintenance tickets are in-memory and reset when the backend restarts.
- This version performs threshold/correlation-based triage, not validated remaining-useful-life prediction. A trained predictive model requires labeled failure and service-history data.

## Existing digital twin

The original four-vehicle simulator, real-time telemetry, historical charts, health alerts, storage adapters and AWS deployment assets are retained.
