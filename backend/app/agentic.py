"""LangGraph multi-agent fleet intelligence.

Agents analyze telemetry and prepare recommendations only. They never control a vehicle.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any, TypedDict

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from langgraph.graph import END, START, StateGraph

router = APIRouter(prefix="/api/agentic", tags=["Agentic AI"])


class ChatInput(BaseModel):
    question: str = Field(min_length=2, max_length=1200)


class TicketInput(BaseModel):
    vehicle_id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=5, max_length=1600)
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")


class AgentState(TypedDict, total=False):
    vehicles: list[dict[str, Any]]
    monitored: list[dict[str, Any]]
    diagnoses: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    fleet_summary: dict[str, Any]
    narrative: str
    trace: list[dict[str, Any]]
    llm_enabled: bool


def _number(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _vehicle_snapshot(vehicle: dict[str, Any]) -> dict[str, Any]:
    latest = vehicle.get("latest") or {}
    return {**vehicle, **latest}


class FleetAgents:
    """Sequential specialist-agent workflow supervised by LangGraph."""

    def __init__(self) -> None:
        workflow = StateGraph(AgentState)
        workflow.add_node("monitor", self.monitor)
        workflow.add_node("diagnose", self.diagnose)
        workflow.add_node("maintain", self.maintain)
        workflow.add_node("optimize", self.optimize)
        workflow.add_node("supervise", self.supervise)
        workflow.add_edge(START, "monitor")
        workflow.add_edge("monitor", "diagnose")
        workflow.add_edge("diagnose", "maintain")
        workflow.add_edge("maintain", "optimize")
        workflow.add_edge("optimize", "supervise")
        workflow.add_edge("supervise", END)
        self.graph = workflow.compile()
        self.last_analysis: dict[str, Any] | None = None
        self.tickets: list[dict[str, Any]] = []

    @staticmethod
    def _add_issue(issues: list[dict[str, Any]], metric: str, value: float,
                   threshold: float, severity: str, message: str) -> None:
        if any(issue["metric"] == metric for issue in issues):
            return
        issues.append({
            "metric": metric, "value": value, "threshold": threshold,
            "severity": severity, "message": message,
        })

    def monitor(self, state: AgentState) -> dict[str, Any]:
        monitored = []
        for original in state.get("vehicles", []):
            vehicle = _vehicle_snapshot(original)
            powertrain = str(vehicle.get("powertrain", "ice")).lower()
            issues: list[dict[str, Any]] = []

            # Powertrain-specific thresholds avoid treating EV pack voltage as 12V voltage.
            if powertrain == "ev":
                rules = [
                    ("engine_temp_c", 75, "high", "critical", "Inverter temperature exceeds the critical limit."),
                    ("engine_temp_c", 65, "high", "warning", "Inverter temperature is elevated."),
                    ("battery_voltage", 320, "low", "critical", "EV pack voltage is critically low."),
                    ("battery_voltage", 350, "low", "warning", "EV pack voltage is below the recommended range."),
                    ("fuel_level_pct", 8, "low", "critical", "EV state of charge is critically low."),
                    ("fuel_level_pct", 15, "low", "warning", "EV state of charge is low."),
                ]
            else:
                rules = [
                    ("engine_temp_c", 115, "high", "critical", "Engine temperature exceeds the critical limit."),
                    ("engine_temp_c", 105, "high", "warning", "Engine temperature is elevated."),
                    ("battery_voltage", 11.6, "low", "critical", "12V battery voltage is critically low."),
                    ("battery_voltage", 12.2, "low", "warning", "12V battery voltage is below the recommended range."),
                    ("fuel_level_pct", 8, "low", "critical", "Fuel reserve is critically low."),
                    ("fuel_level_pct", 12, "low", "warning", "Fuel level is low."),
                ]

            for metric, threshold, direction, severity, message in rules:
                value = _number(vehicle.get(metric))
                if value is None:
                    continue
                breached = value >= threshold if direction == "high" else value <= threshold
                if breached:
                    self._add_issue(issues, metric, value, threshold, severity, message)

            for metric, threshold, direction, message in [
                ("health_score", 50, "low", "Vehicle health score is critical."),
                ("health_score", 70, "low", "Vehicle health needs attention."),
                ("speed_kmh", 130, "high", "Speed exceeds the configured fleet threshold."),
                ("rpm", 5500, "high", "Engine RPM is unusually high."),
            ]:
                value = _number(vehicle.get(metric))
                if value is not None and (value >= threshold if direction == "high" else value <= threshold):
                    severity = "critical" if metric == "health_score" and threshold == 50 else "warning"
                    self._add_issue(issues, metric, value, threshold, severity, message)

            flag_labels = {
                "engine_temp_c": "Inverter temperature" if powertrain == "ev" else "Engine temperature",
                "battery_voltage": "EV pack voltage" if powertrain == "ev" else "12V battery voltage",
                "fuel_level_pct": "EV state of charge" if powertrain == "ev" else "Fuel level",
                "health_score": "Vehicle health score",
                "speed_kmh": "Vehicle speed",
                "rpm": "Engine RPM",
            }
            for metric, severity in (vehicle.get("flags") or {}).items():
                if severity and not any(issue["metric"] == metric for issue in issues):
                    normalized = "critical" if str(severity).lower() == "critical" else "warning"
                    label = flag_labels.get(str(metric), str(metric))
                    issues.append({
                        "metric": str(metric), "value": None, "threshold": None,
                        "severity": normalized, "message": f"Existing vehicle monitor flag: {label}.",
                    })

            status = (
                "critical" if any(issue["severity"] == "critical" for issue in issues)
                else "warning" if issues else "healthy"
            )
            monitored.append({
                "vehicle_id": vehicle.get("vehicle_id", "unknown"),
                "name": vehicle.get("name", vehicle.get("vehicle_id", "Vehicle")),
                "model": vehicle.get("model", ""),
                "powertrain": powertrain,
                "health_score": _number(vehicle.get("health_score")),
                "telemetry": {
                    key: vehicle.get(key) for key in (
                        "speed_kmh", "engine_temp_c", "battery_voltage",
                        "fuel_level_pct", "rpm", "brake_status",
                    )
                },
                "issues": issues,
                "status": status,
            })

        trace = state.get("trace", []) + [{
            "agent": "Vehicle Monitoring Agent", "status": "completed",
            "summary": f"Inspected {len(monitored)} vehicle snapshots and evaluated powertrain-specific thresholds.",
            "tools": ["read_fleet_telemetry", "evaluate_health_thresholds"],
        }]
        return {"monitored": monitored, "trace": trace}

    def diagnose(self, state: AgentState) -> dict[str, Any]:
        diagnoses = []
        for vehicle in state.get("monitored", []):
            metrics = {issue["metric"] for issue in vehicle["issues"]}
            causes = []
            if "engine_temp_c" in metrics:
                system = "inverter cooling system" if vehicle["powertrain"] == "ev" else "engine cooling system"
                causes.append(f"Possible {system} issue or sustained high-load operation; inspect cooling components.")
            if "battery_voltage" in metrics:
                system = "EV battery pack" if vehicle["powertrain"] == "ev" else "12V battery and charging system"
                causes.append(f"Possible {system} fault or sensor/connection issue.")
            if "fuel_level_pct" in metrics:
                causes.append("Low fuel reserve or state of charge; plan refueling or charging.")
            if "health_score" in metrics:
                causes.append("Recent or recurring alerts may be reducing the vehicle health score.")
            if "speed_kmh" in metrics:
                causes.append("Review the driving event and configured fleet speed policy.")
            if "rpm" in metrics:
                causes.append("Sustained high engine load or transmission downshift; inspect powertrain and service history.")
            if not causes:
                causes.append(
                    "No abnormal pattern found in the latest snapshot."
                    if not metrics else "Inspect flagged telemetry and compare it with historical readings."
                )
            diagnoses.append({
                "vehicle_id": vehicle["vehicle_id"], "likely_causes": causes,
                "evidence": vehicle["issues"],
                "confidence": "rule-based triage; technician verification required",
            })
        trace = state.get("trace", []) + [{
            "agent": "Diagnostic Reasoning Agent", "status": "completed",
            "summary": "Correlated abnormal sensor signals and generated evidence-linked hypotheses.",
            "tools": ["correlate_sensor_signals", "rank_diagnostic_hypotheses"],
        }]
        return {"diagnoses": diagnoses, "trace": trace}

    def maintain(self, state: AgentState) -> dict[str, Any]:
        recommendations = []
        actions = {
            "engine_temp_c": "Safely stop when possible and arrange a cooling-system inspection before continued operation.",
            "battery_voltage": "Schedule an appropriate battery-pack or 12V battery and charging-system inspection.",
            "fuel_level_pct": "Refuel or recharge before dispatch and verify the sensor if readings appear inconsistent.",
            "health_score": "Review recent alerts and schedule a comprehensive vehicle inspection.",
            "speed_kmh": "Review the driving event and reinforce the fleet speed policy.",
            "rpm": "Inspect engine load and service history.",
        }
        for vehicle in state.get("monitored", []):
            diagnosis = next(
                (item for item in state.get("diagnoses", []) if item["vehicle_id"] == vehicle["vehicle_id"]),
                {},
            )
            for issue in vehicle["issues"]:
                recommendations.append({
                    "id": f"{vehicle['vehicle_id']}-{issue['metric']}",
                    "vehicle_id": vehicle["vehicle_id"],
                    "issue": issue["message"],
                    "priority": "critical" if issue["severity"] == "critical" else "high",
                    "action": actions.get(issue["metric"], "Have a qualified technician inspect the flagged sensor."),
                    "diagnostic_context": (diagnosis.get("likely_causes") or ["Review telemetry."])[0],
                    "requires_human_approval": True,
                })
        recommendations.sort(key=lambda item: 0 if item["priority"] == "critical" else 1)
        trace = state.get("trace", []) + [{
            "agent": "Predictive Maintenance Agent", "status": "completed",
            "summary": f"Prepared {len(recommendations)} human-reviewed maintenance recommendations.",
            "tools": ["prioritize_maintenance", "draft_service_recommendations"],
        }]
        return {"recommendations": recommendations, "trace": trace}

    def optimize(self, state: AgentState) -> dict[str, Any]:
        vehicles = state.get("monitored", [])
        critical = sum(vehicle["status"] == "critical" for vehicle in vehicles)
        warning = sum(vehicle["status"] == "warning" for vehicle in vehicles)
        healthy = len(vehicles) - critical - warning
        ranked = sorted(
            vehicles,
            key=lambda vehicle: (
                0 if vehicle["status"] == "critical" else 1 if vehicle["status"] == "warning" else 2,
                vehicle.get("health_score") if vehicle.get("health_score") is not None else 101,
            ),
        )
        highest = ranked[0]["vehicle_id"] if ranked and ranked[0]["status"] != "healthy" else None
        trace = state.get("trace", []) + [{
            "agent": "Fleet Optimization Agent", "status": "completed",
            "summary": f"Ranked fleet risk: {critical} critical, {warning} warning, {healthy} healthy.",
            "tools": ["rank_fleet_risk", "prioritize_vehicle_attention"],
        }]
        return {
            "fleet_summary": {
                "total": len(vehicles), "critical": critical, "warning": warning,
                "healthy": healthy, "highest_priority_vehicle": highest,
            },
            "trace": trace,
        }

    async def _llm(self, prompt: str) -> str | None:
        api_key = os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")
        if not api_key:
            return None
        base_url = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        model = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
        try:
            async with httpx.AsyncClient(timeout=18.0) as client:
                response = await client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model, "temperature": 0.2, "max_tokens": 350,
                        "messages": [
                            {"role": "system", "content": (
                                "You are a fleet diagnostic supervisor. Use only supplied evidence. "
                                "Never claim a mechanical fault is certain. Never issue vehicle-control commands."
                            )},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            return None

    async def supervise(self, state: AgentState) -> dict[str, Any]:
        summary = state.get("fleet_summary", {})
        evidence = {
            "fleet_summary": summary,
            "vehicles": [
                {"vehicle_id": vehicle["vehicle_id"], "status": vehicle["status"], "issues": vehicle["issues"]}
                for vehicle in state.get("monitored", [])
            ],
        }
        llm_summary = await self._llm(
            "Summarize this fleet scan, explain the highest risk and safe next steps: " + str(evidence)
        )
        narrative = llm_summary or (
            f"Fleet scan complete: {summary.get('critical', 0)} critical, "
            f"{summary.get('warning', 0)} warning and {summary.get('healthy', 0)} healthy vehicles. "
            + (
                f"Prioritize {summary['highest_priority_vehicle']}. "
                if summary.get("highest_priority_vehicle") else "No vehicle currently breaches configured thresholds. "
            )
            + "Recommendations require qualified human review."
        )
        trace = state.get("trace", []) + [{
            "agent": "AI Supervisor Agent", "status": "completed",
            "summary": "Combined specialist outputs into a fleet decision brief.",
            "tools": ["synthesize_agent_outputs", "prepare_decision_brief"],
        }]
        return {"narrative": narrative, "llm_enabled": bool(llm_summary), "trace": trace}

    async def analyze(self, fleet: list[dict[str, Any]]) -> dict[str, Any]:
        result = await self.graph.ainvoke({"vehicles": fleet})
        diagnoses = {item["vehicle_id"]: item for item in result.get("diagnoses", [])}
        vehicles = [
            {
                **vehicle,
                "diagnosis": diagnoses.get(vehicle["vehicle_id"], {}),
                "recommendations": [
                    item for item in result.get("recommendations", [])
                    if item["vehicle_id"] == vehicle["vehicle_id"]
                ],
            }
            for vehicle in result.get("monitored", [])
        ]
        output = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "vehicle_count": len(vehicles), "vehicles": vehicles,
            "fleet_summary": result.get("fleet_summary", {}),
            "recommendations": result.get("recommendations", []),
            "summary": result.get("narrative", ""),
            "agent_trace": result.get("trace", []),
            "llm_enabled": result.get("llm_enabled", False),
        }
        self.last_analysis = output
        return output

    def _deterministic_chat(self, question: str) -> str:
        analysis = self.last_analysis
        if not analysis:
            return "Run fleet analysis first so I can answer from current telemetry."
        q = question.lower()
        vehicles = analysis.get("vehicles", [])
        for vehicle in vehicles:
            vid = str(vehicle.get("vehicle_id", "")).lower()
            name = str(vehicle.get("name", "")).lower()
            if (vid and vid in q) or (name and name in q):
                issues = vehicle.get("issues") or []
                causes = (vehicle.get("diagnosis") or {}).get("likely_causes") or []
                issue_text = "; ".join(issue["message"] for issue in issues) or "No configured threshold breach detected."
                cause_text = f" Likely cause: {causes[0]}" if causes else ""
                health = vehicle.get("health_score")
                health_text = f" Health score: {int(health) if health is not None else 'N/A'}."
                return f"{vehicle['name']} ({vehicle['vehicle_id']}) is {vehicle['status']}.{health_text} {issue_text}{cause_text}"
        if any(word in q for word in ("ticket", "draft", "approval", "approve")):
            pending = sum(item["status"] == "pending_approval" for item in self.tickets)
            approved = sum(item["status"] == "approved_by_manager" for item in self.tickets)
            return f"There are {len(self.tickets)} maintenance ticket(s): {pending} pending approval and {approved} approved by manager."
        if any(word in q for word in ("recommend", "action", "service", "fix", "maintain")):
            recs = analysis.get("recommendations") or []
            if not recs:
                return "No maintenance recommendations are currently open."
            top = recs[:3]
            lines = "; ".join(f"{r['vehicle_id']} ({r['priority']}): {r['action']}" for r in top)
            return f"{len(recs)} recommendation(s) prepared (human approval required). Top items: {lines}"
        return analysis["summary"]

    async def chat(self, question: str) -> str:
        if not self.last_analysis:
            return "Run fleet analysis first so I can answer from current telemetry."
        answer = await self._llm(
            "Answer this fleet operator question using only this evidence. Distinguish observations "
            f"from hypotheses. Question: {question}. Evidence: {self.last_analysis}"
        )
        return answer or self._deterministic_chat(question)


engine = FleetAgents()


def _fleet(request: Request) -> list[dict[str, Any]]:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="Vehicle runtime not ready")
    return runtime.service.fleet()


@router.get("/status")
def status() -> dict[str, Any]:
    return {
        "status": "ready", "framework": "LangGraph", "agents": 5,
        "llm_configured": bool(os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")),
    }


@router.post("/analyze")
async def analyze(request: Request) -> dict[str, Any]:
    return await engine.analyze(_fleet(request))


@router.post("/chat")
async def chat(body: ChatInput) -> dict[str, str]:
    return {"answer": await engine.chat(body.question)}


@router.get("/tickets")
def tickets() -> dict[str, Any]:
    return {"tickets": engine.tickets}


@router.post("/tickets", status_code=201)
def create_ticket(body: TicketInput, request: Request) -> dict[str, Any]:
    known = {vehicle["vehicle_id"] for vehicle in _fleet(request)}
    if body.vehicle_id not in known:
        raise HTTPException(status_code=404, detail="Unknown vehicle")
    ticket = {
        "ticket_id": "MT-" + uuid.uuid4().hex[:8].upper(),
        **body.model_dump(),
        "status": "pending_approval",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    engine.tickets.insert(0, ticket)
    return ticket


@router.post("/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id: str) -> dict[str, Any]:
    ticket = next((item for item in engine.tickets if item["ticket_id"] == ticket_id), None)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if ticket["status"] != "approved_by_manager":
        ticket["status"] = "approved_by_manager"
        ticket["approved_at"] = datetime.now(timezone.utc).isoformat()
    return ticket
