# Agentic AI-Powered Vehicle Digital Twin Platform

A real-time vehicle digital twin enhanced with a LangGraph multi-agent intelligence layer. A drive-cycle simulator streams telemetry into a FastAPI service with anomaly detection, WebSocket live updates, a React dashboard, and five specialist agents that monitor fleet health, diagnose abnormal readings, prioritize maintenance, and manage human-approved service drafts.

## System Architecture

```mermaid
flowchart LR
    subgraph Sim["Telemetry Simulator"]
        S["simulator.py (4 vehicles: VT-101, VT-204, VT-318 EV, VT-427)"]
    end

    subgraph Frontend["Frontend (Nginx + React / Vite)"]
        UI["React Dashboard (Recharts, Chassis Twin, Agentic AI Command Center)"]
        NGX["Nginx Reverse Proxy (/api, /health, /ws)"]
    end

    subgraph Backend["Backend (FastAPI)"]
        API["REST API & WebSocket /ws"]
        SVC["TwinService & Anomaly Detector"]
        FAN["Async WebSocket Fanout"]
        AG["LangGraph Multi-Agent Router (/api/agentic)"]
    end

    subgraph Storage["Pluggable Storage & Cache"]
        MEM["Local Memory Mode (store, cache, archive)"]
        AWS["AWS Mode (DynamoDB, Redis Pub/Sub, S3)"]
    end

    LLM["Optional OpenAI-Compatible LLM (Groq / OpenAI API)"]

    S -- "GET /api/vehicles & POST /api/telemetry" --> API
    API --> SVC
    SVC --> MEM
    SVC --> AWS
    SVC -- "Live Telemetry Events" --> FAN
    FAN -- "WebSocket Push" --> NGX
    NGX <--> UI
    UI -- "HTTP /api & /health" --> NGX
    NGX --> API
    NGX --> AG
    AG -- "Reads Fleet Snapshot" --> SVC
    AG -. "Optional Explanations" .-> LLM
```

### LangGraph Multi-Agent Workflow

```mermaid
flowchart TD
    START(["START"]) --> M["Vehicle Monitoring Agent<br/>(Powertrain-specific thresholds & health score)"]
    M --> D["Diagnostic Reasoning Agent<br/>(Correlates signals & generates likely causes)"]
    D --> P["Predictive Maintenance Agent<br/>(Prioritizes recommendations for human review)"]
    P --> O["Fleet Optimization Agent<br/>(Ranks fleet risk & highest-priority vehicle)"]
    O --> S["AI Supervisor Agent<br/>(Fleet brief via optional LLM or deterministic rules)"]
    S --> END(["END"])

    P -. "Create approval draft" .-> T["Maintenance Tickets<br/>(pending_approval → approved_by_manager)"]
```

## Agentic AI Features

1. **Vehicle Monitoring Agent** — evaluates live telemetry using powertrain-specific thresholds (ICE 12V battery & engine temperature vs. EV pack voltage & inverter temperature), RPM, speed, fuel/state of charge, health score, and existing monitor flags with human-readable powertrain labels.
2. **Diagnostic Reasoning Agent** — correlates abnormal sensor signals and generates evidence-linked likely causes (including cooling, battery/pack, fuel/SoC, health score, speed, and high-RPM hypotheses).
3. **Predictive Maintenance Agent** — prioritizes issues (`critical` / `high`) and drafts human-reviewed maintenance recommendations.
4. **Fleet Optimization Agent** — ranks vehicle risk and identifies the highest-priority vehicle.
5. **AI Supervisor Agent** — coordinates the workflow and produces a fleet decision brief; optionally uses a Groq/OpenAI-compatible LLM.

Without an API key, the full LangGraph workflow runs deterministically, including a question-aware chat fallback grounded in the latest fleet analysis (supports vehicle-specific queries such as `VT-318`, maintenance recommendations, and ticket counts).

## Stack

- **Frontend:** React 18, Vite 6, Recharts, Nginx (Docker)
- **Backend:** Python 3.12, FastAPI, Pydantic, WebSockets, LangGraph, httpx
- **Storage Adapters:** In-memory (default for Docker/local) or AWS (DynamoDB, S3, Redis)
- **Optional LLM:** Groq / OpenAI-compatible chat-completions API
- **Infrastructure & CI:** Docker Compose, AWS CloudFormation (`aws/template.yaml`), GitHub Actions (`.github/workflows/test.yml`)

## Run with Docker Compose (Recommended)

```bash
docker compose up --build -d
```

- Dashboard: http://localhost:8080
- Health check: http://localhost:8080/health
- Stop stack: `docker compose down`

Docker Compose starts three services:
- `backend` — FastAPI API and WebSocket server (`STORE_BACKEND=memory`)
- `frontend` — built React dashboard served by Nginx on port `8080`, proxying `/api/`, `/health`, and `/ws`
- `simulator` — discovers the vehicle catalog, backfills 60 seconds of telemetry, and streams one reading per vehicle every second

## Run Locally (Without Docker)

Backend (from repository root):

```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1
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

Simulator (third terminal):

```bash
python simulator/simulator.py
```

Open the Vite dashboard at http://localhost:5173 and API docs at http://localhost:8000/docs.

## Optional LLM Configuration

Set these environment variables in the backend environment (do not commit real API keys):

```env
LLM_API_KEY=your_api_key
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.3-70b-versatile
```

Without a key, all five agents run deterministically using telemetry rules.

## API Reference

### Digital Twin & Telemetry

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Service and active storage/cache/archive status |
| GET | `/api/vehicles` | List registered fleet vehicles and latest snapshots |
| GET | `/api/vehicles/{vehicle_id}` | Fetch a single vehicle snapshot |
| GET | `/api/vehicles/{vehicle_id}/history` | Fetch recent telemetry history (`limit` 1–500) |
| GET | `/api/alerts` | List recent health alerts (optional `vehicle_id` filter) |
| GET | `/api/archive` | List recent raw archived telemetry batches |
| POST | `/api/telemetry` | Ingest a batch of telemetry readings (`202 Accepted`) |
| WS | `/ws` | Initial fleet snapshot followed by live telemetry & alert events |

### Agentic AI & Maintenance Approvals

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/agentic/status` | Agent readiness, framework, and LLM configuration |
| POST | `/api/agentic/analyze` | Run the five-agent LangGraph fleet workflow |
| POST | `/api/agentic/chat` | Ask a fleet question grounded in the latest analysis |
| GET | `/api/agentic/tickets` | List maintenance approval drafts |
| POST | `/api/agentic/tickets` | Create a maintenance approval draft (`201 Created`) |
| POST | `/api/agentic/tickets/{ticket_id}/approve` | Record manager approval (idempotent) |

Example:

```bash
curl -X POST http://localhost:8080/api/agentic/analyze
```

## Testing

Backend test suite:

```bash
cd backend
pip install -r requirements-dev.txt
STORE_BACKEND=memory AWS_EC2_METADATA_DISABLED=true pytest -v
```

Frontend production build:

```bash
cd frontend
npm install
npm run build
```

## Repository Layout

```text
backend/
  app/
    main.py            FastAPI app, REST endpoints, and /ws WebSocket server
    runtime.py         Runtime wiring for memory and AWS backends + fanout
    service.py         Telemetry ingestion, cooldown suppression, fleet snapshots
    anomaly.py         Domain thresholds, rolling deviation checks, health score
    agentic.py         LangGraph 5-agent workflow, deterministic chat, tickets
    aws_store.py       DynamoDB, Redis, and S3 adapters
    memory.py          In-memory store, cache, and archive adapters
    catalog.py         Registered four-vehicle fleet catalog
  tests/               pytest suite covering service, anomaly, AWS, and agentic flows
frontend/
  src/
    App.jsx            Dashboard layout, live WebSocket updates, charts, alerts
    AgenticPanel.jsx   Agentic AI Command Center & ticket approval workflow
    Chassis.jsx        Vehicle-specific SVG twin schematic
    format.js          Powertrain-aware labels and formatting helpers
    styles.css         Dark olive/charcoal console theme
  nginx.conf           Reverse proxy for /api, /health, and /ws
simulator/
  simulator.py         Drive-cycle telemetry simulator with intentional faults
aws/
  template.yaml        CloudFormation template (ECS Fargate, DynamoDB, S3, ALB)
  deploy.ps1           Deployment helper script
docker-compose.yml     Local multi-container orchestration
```

## Safety and Limitations

- Agents do not send commands to steering, brakes, throttle, battery management, or other vehicle-control systems.
- Maintenance recommendations are advisory and require qualified human review and approval.
- Demo thresholds must be calibrated against manufacturer specifications before real-world use.
- Maintenance tickets and in-memory telemetry reset when the backend container restarts.
- This version performs threshold and correlation-based triage, not validated remaining-useful-life prediction. A trained predictive model requires labeled failure and service-history data.
