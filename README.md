# Vehicle Digital Twin

A local, cloud-ready vehicle telemetry demo. A Python simulator sends readings for a mixed fleet to a FastAPI service. The service checks vehicle health, stores readings, and streams updates to a React dashboard over WebSockets.

## Features

- Four simulated vehicles, including an EV, with one-minute history backfill and live readings.
- Live speed, temperature, voltage, fuel, RPM, brake state, odometer, and health score.
- Historical charts, threshold and anomaly alerts, and a vehicle fleet selector.
- In-memory storage for a quick local start, with optional DynamoDB, Redis, and S3 adapters.
- Dockerfiles for the API and dashboard.

## Run locally

Run with three terminals, or use Docker Compose for the entire local stack.

### Docker Compose

From the repository root, run:

```powershell
docker compose up --build
```

Open `http://localhost:8080`. Compose starts the API, dashboard, and simulator together. Use `docker compose down` to stop them.

### 1. Start the API

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API and interactive API docs are at `http://127.0.0.1:8000` and `http://127.0.0.1:8000/docs`.

### 2. Start the dashboard

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

### 3. Start the simulator

```powershell
py simulator/simulator.py
```

The simulator reads the vehicle catalog from the API, backfills 60 seconds of sample data, then sends a fleet update every second. Set `BACKFILL_SECONDS`, `TELEMETRY_INTERVAL`, or `API_BASE` to adjust its behavior.

## API overview

| Route | Purpose |
| --- | --- |
| `GET /health` | Service and storage status |
| `GET /api/vehicles` | Current fleet snapshots |
| `GET /api/vehicles/{vehicle_id}/history?limit=120` | Recent readings |
| `GET /api/alerts?limit=40` | Recent health alerts |
| `POST /api/telemetry` | Ingest a batch of readings |
| `WS /ws` | Live fleet snapshots and telemetry |

## AWS deployment

The AWS stack deploys the API, dashboard, and simulator as one ECS Fargate task behind an Application Load Balancer. It creates two DynamoDB tables for readings and alerts, a private S3 archive bucket with a 90-day lifecycle, and CloudWatch logs. The API uses in-process live fanout in the single task, so Redis is not required for this deployment.

Prerequisites: an AWS account with permissions to create networking, ECS, ECR, IAM, load balancer, DynamoDB, S3, and CloudWatch resources; AWS CLI credentials; and Docker Desktop. From the repository root, run:

```powershell
.\aws\deploy.ps1 -Region us-east-1
```

The script builds and pushes the three images to ECR, deploys `aws/template.yaml`, then prints the dashboard URL. Choose a region available in your AWS account. The stack creates billable cloud resources; remove it when you finish with `aws cloudformation delete-stack --stack-name vehicle-twin --region us-east-1`. Empty the S3 archive bucket first if it contains objects, because AWS does not delete non-empty buckets.

This demo exposes HTTP on port 80. For a production site, add a domain and HTTPS listener with an ACM certificate, and review the stack's access and data retention settings.

## Optional Redis fanout for distributed API servers

For deployments with multiple API servers, set `STORE_BACKEND=aws`, `CACHE_BACKEND=redis`, `REDIS_URL`, `DYNAMODB_TABLE_TELEMETRY`, `DYNAMODB_TABLE_ALERTS`, `S3_BUCKET`, and `AWS_REGION`. AWS credentials should come from the standard AWS credential chain or task role; the settings also accept `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` for local development.

The AWS adapters can create DynamoDB tables and an S3 bucket when they are missing, which is useful for a manually configured environment. The deployment template provisions these resources and grants the task access through an IAM role. Keep credentials out of source control.

## Containers

`backend/Dockerfile` builds the API image, and `frontend/Dockerfile` builds the static dashboard served by Nginx. The frontend container expects an API service reachable as `backend:8000`. Put both containers on the same network and expose the frontend's port 80.

## Project layout

```text
backend/    FastAPI routes, telemetry processing, health checks, storage adapters
frontend/   React dashboard, live charts, vehicle twin schematic
simulator/  Deterministic multi-vehicle telemetry generator
```
