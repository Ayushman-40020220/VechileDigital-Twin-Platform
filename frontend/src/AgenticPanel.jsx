import { useEffect, useState } from "react";

export default function AgenticPanel() {
  const [status, setStatus] = useState(null);
  const [data, setData] = useState(null);
  const [tickets, setTickets] = useState([]);
  const [question, setQuestion] = useState("Which vehicle needs maintenance urgently?");
  const [answer, setAnswer] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function requestJson(path, options) {
    const response = await fetch("/api/agentic/" + path, options);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "Request failed");
    return body;
  }

  async function post(path, body = {}) {
    return requestJson(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  async function loadMeta() {
    try {
      const [statusBody, ticketBody] = await Promise.all([
        requestJson("status"),
        requestJson("tickets"),
      ]);
      setStatus(statusBody);
      setTickets(ticketBody.tickets || []);
    } catch {
      /* metadata is retried on next action */
    }
  }

  useEffect(() => {
    loadMeta();
  }, []);

  async function refreshTickets() {
    const body = await requestJson("tickets");
    setTickets(body.tickets || []);
  }

  async function run() {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const [analysis] = await Promise.all([post("analyze"), refreshTickets()]);
      setData(analysis);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function ask(e) {
    e.preventDefault();
    if (busy || !question.trim()) return;
    setBusy(true);
    setError("");
    try {
      const body = await post("chat", { question: question.trim() });
      setAnswer(body.answer);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function createTicket(rec) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await post("tickets", {
        vehicle_id: rec.vehicle_id,
        title: rec.issue,
        description: `${rec.action} ${rec.diagnostic_context}`.trim(),
        priority: rec.priority,
      });
      await refreshTickets();
      setNotice(`Created approval draft ${created.ticket_id} for ${created.vehicle_id}.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function approveTicket(ticketId) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await post(`tickets/${encodeURIComponent(ticketId)}/approve`);
      setTickets((current) =>
        current.map((item) => (item.ticket_id === updated.ticket_id ? updated : item))
      );
      setNotice(`Approved maintenance ticket ${updated.ticket_id}.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="agentic">
      <div className="agentic-head">
        <div>
          <p className="eyebrow">LangGraph · Multi-agent intelligence</p>
          <h2>Agentic AI Command Center</h2>
          <p className="note">
            Five specialist agents monitor, investigate, prioritize and prepare human-reviewed maintenance actions.
          </p>
        </div>
        <div className="agentic-controls">
          {status && (
            <span className="agentic-mode">
              {status.framework} · {status.agents} agents ·{" "}
              {status.llm_configured ? "LLM enabled" : "Deterministic mode"}
            </span>
          )}
          <button type="button" className="btn-primary" onClick={run} disabled={busy}>
            {busy ? "Working…" : "Run fleet analysis"}
          </button>
        </div>
      </div>

      {error && <p className="agentic-error">{error}</p>}
      {notice && <p className="agentic-notice">{notice}</p>}

      {data && (
        <div className="agentic-body">
          <div className="agentic-kpis">
            {Object.entries(data.fleet_summary || {}).map(([key, value]) => (
              <div key={key} className="agentic-kpi">
                <span>{key.replaceAll("_", " ")}</span>
                <strong>{String(value ?? "—")}</strong>
              </div>
            ))}
          </div>

          <p className="agentic-summary">{data.summary}</p>

          <div className="agentic-section">
            <h3>Agent execution trace</h3>
            <ul className="agentic-trace">
              {(data.agent_trace || []).map((step) => (
                <li key={step.agent}>
                  <span className="agentic-check" aria-hidden="true">✓</span>
                  <div>
                    <strong>{step.agent}</strong> — {step.summary}
                  </div>
                </li>
              ))}
            </ul>
          </div>

          <div className="agentic-section">
            <h3>Vehicle diagnoses</h3>
            <div className="agentic-grid">
              {(data.vehicles || []).map((vehicle) => (
                <article key={vehicle.vehicle_id} className="agentic-card" data-status={vehicle.status}>
                  <div className="agentic-card-head">
                    <strong>
                      {vehicle.name} ({vehicle.vehicle_id})
                    </strong>
                    <span className={`badge badge-${vehicle.status}`}>{vehicle.status}</span>
                  </div>
                  <p>
                    {vehicle.issues.length
                      ? vehicle.issues.map((issue) => issue.message).join(" · ")
                      : "No configured threshold breach detected."}
                  </p>
                  {vehicle.diagnosis?.likely_causes?.map((cause) => (
                    <small key={cause} className="agentic-cause">
                      Possible cause: {cause}
                    </small>
                  ))}
                </article>
              ))}
            </div>
          </div>

          <div className="agentic-section">
            <h3>Maintenance recommendations · human approval required</h3>
            {(data.recommendations || []).length === 0 ? (
              <p className="note">No maintenance recommendations right now.</p>
            ) : (
              <div className="agentic-list">
                {data.recommendations.map((rec) => (
                  <article key={rec.id} className="agentic-card agentic-rec" data-status={rec.priority}>
                    <div>
                      <div className="agentic-card-head">
                        <strong>{rec.vehicle_id}</strong>
                        <span className={`badge badge-${rec.priority}`}>{rec.priority}</span>
                      </div>
                      <p>
                        {rec.issue} {rec.action}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={busy}
                      onClick={() => createTicket(rec)}
                    >
                      Create approval draft
                    </button>
                  </article>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      <div className="agentic-section">
        <h3>Maintenance approval drafts ({tickets.length})</h3>
        {tickets.length === 0 ? (
          <p className="note">No approval drafts yet. Run fleet analysis and create a draft from a recommendation.</p>
        ) : (
          <div className="agentic-list">
            {tickets.map((ticket) => {
              const approved = ticket.status === "approved_by_manager";
              return (
                <article
                  key={ticket.ticket_id}
                  className="agentic-card agentic-rec"
                  data-status={approved ? "healthy" : ticket.priority}
                >
                  <div>
                    <div className="agentic-card-head">
                      <strong>
                        {ticket.ticket_id} · {ticket.vehicle_id}
                      </strong>
                      <div className="agentic-badges">
                        <span className={`badge badge-${ticket.priority}`}>{ticket.priority}</span>
                        <span className={`badge ${approved ? "badge-healthy" : "badge-warning"}`}>
                          {approved ? "Approved" : "Pending approval"}
                        </span>
                      </div>
                    </div>
                    <p>
                      <strong>{ticket.title}</strong> — {ticket.description}
                    </p>
                  </div>
                  {!approved && (
                    <button
                      type="button"
                      className="btn-primary"
                      disabled={busy}
                      onClick={() => approveTicket(ticket.ticket_id)}
                    >
                      Approve draft
                    </button>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </div>

      <form className="agentic-chat" onSubmit={ask}>
        <label htmlFor="fleet-agent-question">Ask your fleet AI</label>
        <div className="agentic-chat-row">
          <input
            id="fleet-agent-question"
            type="text"
            placeholder="Ask about a vehicle, urgent maintenance, or tickets…"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button type="submit" className="btn-primary" disabled={busy || !question.trim()}>
            Ask
          </button>
        </div>
        {answer && <p className="agentic-answer">{answer}</p>}
      </form>

      <small className="note agentic-disclaimer">
        LLM summaries are optional; deterministic telemetry analysis works without an API key. AI recommendations are advisory, not vehicle-control commands.
      </small>
    </section>
  );
}
