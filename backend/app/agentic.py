"""LangGraph multi-agent fleet intelligence. Agents only analyze and recommend; they never control a vehicle."""
from __future__ import annotations
import os, uuid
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
    vehicle_id: str
    title: str
    description: str
    priority: str = "medium"

class State(TypedDict, total=False):
    vehicles: list[dict]
    monitored: list[dict]
    diagnoses: list[dict]
    recommendations: list[dict]
    fleet_summary: dict
    narrative: str
    trace: list[dict]
    llm_enabled: bool


def val(row, key):
    try: return float(row.get(key)) if row.get(key) is not None else None
    except (TypeError, ValueError): return None

class FleetAgents:
    def __init__(self):
        graph=StateGraph(State)
        graph.add_node("monitor",self.monitor); graph.add_node("diagnose",self.diagnose)
        graph.add_node("maintain",self.maintain); graph.add_node("optimize",self.optimize)
        graph.add_node("supervise",self.supervise)
        graph.add_edge(START,"monitor"); graph.add_edge("monitor","diagnose")
        graph.add_edge("diagnose","maintain"); graph.add_edge("maintain","optimize")
        graph.add_edge("optimize","supervise"); graph.add_edge("supervise",END)
        self.graph=graph.compile(); self.last=None; self.tickets=[]
    def monitor(self,s):
        out=[]
        for v in s.get("vehicles",[]):
            x={**v,**(v.get("latest") or {})}; issues=[]
            rules=[("engine_temp_c",105,"high","Engine temperature exceeds critical limit."),("battery_voltage",11.5,"low","Battery voltage is critically low."),("fuel_level_pct",10,"low","Fuel reserve is critically low."),("health_score",50,"low","Vehicle health score is critical."),("engine_temp_c",95,"high","Engine temperature is elevated."),("battery_voltage",12,"low","Battery voltage needs inspection."),("fuel_level_pct",20,"low","Fuel level is low."),("health_score",70,"low","Vehicle health needs attention."),("speed_kmh",130,"high","Speed exceeds fleet threshold."),("rpm",5500,"high","RPM is unusually high.")]
            for metric,limit,direction,message in rules:
                value=val(x,metric)
                if value is None or any(i["metric"]==metric for i in issues): continue
                if (value>=limit if direction=="high" else value<=limit):
                    issues.append({"metric":metric,"value":value,"threshold":limit,"severity":"critical" if limit in (105,11.5,10,50) else "warning","message":message})
            for metric,severity in (x.get("flags") or {}).items():
                if severity and not any(i["metric"]==metric for i in issues): issues.append({"metric":metric,"severity":str(severity),"message":f"Existing monitor flag: {metric}."})
            status="critical" if any(i["severity"]=="critical" for i in issues) else "warning" if issues else "healthy"
            out.append({"vehicle_id":x.get("vehicle_id","unknown"),"name":x.get("name","Vehicle"),"powertrain":x.get("powertrain"),"health_score":val(x,"health_score"),"telemetry":{k:x.get(k) for k in ("speed_kmh","engine_temp_c","battery_voltage","fuel_level_pct","rpm") },"issues":issues,"status":status})
        trace=s.get("trace",[])+[{"agent":"Vehicle Monitoring Agent","status":"completed","summary":f"Inspected {len(out)} vehicle snapshots and evaluated telemetry thresholds.","tools":["read_fleet_telemetry","evaluate_health_thresholds"]}]
        return {"monitored":out,"trace":trace}
    def diagnose(self,s):
        ds=[]
        for v in s.get("monitored",[]):
            metrics={i["metric"] for i in v["issues"]}; causes=[]
            if "engine_temp_c" in metrics: causes.append("Possible cooling-system issue or sustained high-load operation; inspect coolant, radiator and fan.")
            if "battery_voltage" in metrics: causes.append("Possible weak 12V battery, charging-system fault or loose connection.")
            if "fuel_level_pct" in metrics: causes.append("Low fuel reserve; refuel and verify sensor if inconsistent.")
            if "health_score" in metrics: causes.append("Recurring alerts may be reducing health; review recent alert history.")
            if "speed_kmh" in metrics: causes.append("Review the driving event and fleet speed policy.")
            if not causes: causes=["No abnormal pattern found in the latest snapshot." if not metrics else "Inspect flagged telemetry and compare with historical readings."]
            ds.append({"vehicle_id":v["vehicle_id"],"likely_causes":causes,"evidence":v["issues"],"confidence":"rule-based triage; technician verification required"})
        return {"diagnoses":ds,"trace":s.get("trace",[])+[{"agent":"Diagnostic Reasoning Agent","status":"completed","summary":"Correlated abnormal sensor signals and generated evidence-linked hypotheses.","tools":["correlate_sensor_signals","rank_diagnostic_hypotheses"]}]}
    def maintain(self,s):
        rec=[]
        actions={"engine_temp_c":"Safely stop when possible and arrange cooling-system inspection before continued operation.","battery_voltage":"Schedule a 12V battery and charging-system test.","fuel_level_pct":"Refuel before dispatch and verify the sensor if readings appear inconsistent.","health_score":"Review recent alerts and schedule a comprehensive inspection.","speed_kmh":"Review the driving event and reinforce fleet speed policy.","rpm":"Inspect engine load and service history."}
        for v in s.get("monitored",[]):
            d=next((z for z in s.get("diagnoses",[]) if z["vehicle_id"]==v["vehicle_id"]),{})
            for i in v["issues"]:
                rec.append({"id":f"{v['vehicle_id']}-{i['metric']}","vehicle_id":v["vehicle_id"],"issue":i["message"],"priority":"critical" if i["severity"]=="critical" else "high","action":actions.get(i["metric"],"Have a qualified technician inspect the flagged sensor."),"diagnostic_context":(d.get("likely_causes") or ["Review telemetry"])[0],"requires_human_approval":True})
        return {"recommendations":rec,"trace":s.get("trace",[])+[{"agent":"Predictive Maintenance Agent","status":"completed","summary":f"Prepared {len(rec)} human-reviewed maintenance recommendations.","tools":["prioritize_maintenance","draft_service_recommendations"]}]}
    def optimize(self,s):
        vs=s.get("monitored",[]); c=sum(v["status"]=="critical" for v in vs); w=sum(v["status"]=="warning" for v in vs); h=len(vs)-c-w
        return {"fleet_summary":{"total":len(vs),"critical":c,"warning":w,"healthy":h,"highest_priority_vehicle":next((v["vehicle_id"] for v in vs if v["status"]=="critical"),next((v["vehicle_id"] for v in vs if v["status"]=="warning"),None))},"trace":s.get("trace",[])+[{"agent":"Fleet Optimization Agent","status":"completed","summary":f"Ranked fleet risk: {c} critical, {w} warning, {h} healthy.","tools":["rank_fleet_risk","prioritize_vehicle_attention"]}]}
    async def llm(self,prompt):
        key=os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")
        if not key: return None
        base=os.getenv("LLM_BASE_URL","https://api.groq.com/openai/v1").rstrip("/")
        model=os.getenv("LLM_MODEL","llama-3.3-70b-versatile")
        try:
            async with httpx.AsyncClient(timeout=18) as client:
                r=await client.post(base+"/chat/completions",headers={"Authorization":f"Bearer {key}"},json={"model":model,"temperature":0.2,"max_tokens":350,"messages":[{"role":"system","content":"You are a fleet diagnostic supervisor. Use only supplied evidence. Never claim a mechanical fault is certain. Never issue vehicle-control commands."},{"role":"user","content":prompt}]})
                r.raise_for_status(); return r.json()["choices"][0]["message"]["content"].strip()
        except Exception: return None
    async def supervise(self,s):
        fs=s.get("fleet_summary",{}); payload={"fleet_summary":fs,"vehicles":[{"vehicle_id":v["vehicle_id"],"status":v["status"],"issues":v["issues"]} for v in s.get("monitored",[])]}
        answer=await self.llm("Summarize this fleet scan, explain the highest risk and safe next steps: "+str(payload))
        summary=answer or f"Fleet scan complete: {fs.get('critical',0)} critical, {fs.get('warning',0)} warning and {fs.get('healthy',0)} healthy vehicles. "+(f"Prioritize {fs['highest_priority_vehicle']}. " if fs.get("highest_priority_vehicle") else "No vehicle currently breaches configured thresholds. ")+"Recommendations require qualified human review."
        return {"narrative":summary,"llm_enabled":bool(answer),"trace":s.get("trace",[])+[{"agent":"AI Supervisor Agent","status":"completed","summary":"Combined specialist outputs into a fleet decision brief.","tools":["synthesize_agent_outputs","prepare_decision_brief"]}]}
    async def analyze(self,fleet):
        result=await self.graph.ainvoke({"vehicles":fleet}); diag={d["vehicle_id"]:d for d in result.get("diagnoses",[])}
        vehicles=[{**v,"diagnosis":diag.get(v["vehicle_id"],{}),"recommendations":[r for r in result.get("recommendations",[]) if r["vehicle_id"]==v["vehicle_id"]]} for v in result.get("monitored",[])]
        out={"generated_at":datetime.now(timezone.utc).isoformat(),"vehicle_count":len(vehicles),"vehicles":vehicles,"fleet_summary":result.get("fleet_summary",{}),"recommendations":result.get("recommendations",[]),"summary":result.get("narrative",""),"agent_trace":result.get("trace",[]),"llm_enabled":result.get("llm_enabled",False)}
        self.last=out; return out
    async def chat(self,q):
        if not self.last: return "Run fleet analysis first so I can answer from current telemetry."
        answer=await self.llm("Answer this fleet operator question using only this evidence. Distinguish observations from hypotheses. Question: "+q+" Evidence: "+str(self.last))
        return answer or self.last["summary"]

engine=FleetAgents()
def fleet(request:Request):
    runtime=getattr(request.app.state,"runtime",None)
    if runtime is None: raise HTTPException(503,"Vehicle runtime not ready")
    return runtime.service.fleet()
@router.get("/status")
def status(): return {"status":"ready","framework":"LangGraph","agents":5,"llm_configured":bool(os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY"))}
@router.post("/analyze")
async def analyze(request:Request): return await engine.analyze(fleet(request))
@router.post("/chat")
async def chat(body:ChatInput): return {"answer":await engine.chat(body.question)}
@router.get("/tickets")
def tickets(): return {"tickets":engine.tickets}
@router.post("/tickets",status_code=201)
def create_ticket(body:TicketInput,request:Request):
    known={v["vehicle_id"] for v in fleet(request)}
    if body.vehicle_id not in known: raise HTTPException(404,"Unknown vehicle")
    ticket={"ticket_id":"MT-"+uuid.uuid4().hex[:8].upper(),**body.model_dump(),"status":"pending_approval","created_at":datetime.now(timezone.utc).isoformat()}; engine.tickets.insert(0,ticket); return ticket
@router.post("/tickets/{ticket_id}/approve")
def approve_ticket(ticket_id:str):
    ticket=next((t for t in engine.tickets if t["ticket_id"]==ticket_id),None)
    if not ticket: raise HTTPException(404,"Ticket not found")
    ticket["status"]="approved_by_manager"; ticket["approved_at"]=datetime.now(timezone.utc).isoformat(); return ticket
