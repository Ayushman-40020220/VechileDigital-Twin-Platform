import { useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Chassis from "./Chassis";
import AgenticPanel from "./AgenticPanel";
import { age, clock, healthTone, metricLabel, metricUnit, number, odometer } from "./format";

const TRENDS = [
  { key: "speed_kmh", color: "#d7f26a" },
  { key: "engine_temp_c", color: "#ff6b3d" },
  { key: "battery_voltage", color: "#8fd0ff" },
  { key: "fuel_level_pct", color: "#f0c14a" },
];

function mergeHistory(previous, id, rows) {
  const known = new Set(rows.map((row) => row.timestamp));
  const extras = (previous[id] || []).filter(
    (row) => !known.has(row.timestamp) && (!rows.length || row.timestamp > rows[rows.length - 1].timestamp)
  );
  return { ...previous, [id]: [...rows, ...extras].slice(-180) };
}

function upsertFleet(fleet, snapshot) {
  if (!fleet.some((vehicle) => vehicle.vehicle_id === snapshot.vehicle_id)) {
    return [
      ...fleet,
      {
        vehicle_id: snapshot.vehicle_id,
        name: snapshot.name,
        model: snapshot.model,
        powertrain: snapshot.powertrain,
        latest: snapshot,
      },
    ];
  }
  return fleet.map((vehicle) =>
    vehicle.vehicle_id === snapshot.vehicle_id ? { ...vehicle, latest: snapshot } : vehicle
  );
}

function mergeAlerts(current, incoming) {
  const map = new Map(current.map((alert) => [alert.alert_id, alert]));
  incoming.forEach((alert) => map.set(alert.alert_id, alert));
  return [...map.values()].sort((a, b) => b.timestamp.localeCompare(a.timestamp)).slice(0, 40);
}

export default function App() {
  const [fleet, setFleet] = useState([]);
  const [selected, setSelected] = useState("VT-204");
  const [history, setHistory] = useState({});
  const [alerts, setAlerts] = useState([]);
  const [archive, setArchive] = useState([]);
  const [link, setLink] = useState("connecting");
  const [stack, setStack] = useState(null);
  const [error, setError] = useState("");
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    let stop = false;

    async function load() {
      try {
        const [fleetRes, alertRes, healthRes, archiveRes] = await Promise.all([
          fetch("/api/vehicles"),
          fetch("/api/alerts?limit=40"),
          fetch("/health"),
          fetch("/api/archive?limit=6"),
        ]);
        if (!fleetRes.ok || !alertRes.ok || !healthRes.ok) throw new Error("API unavailable");
        const fleetBody = await fleetRes.json();
        const alertBody = await alertRes.json();
        const healthBody = await healthRes.json();
        const archiveBody = archiveRes.ok ? await archiveRes.json() : { objects: [] };
        if (stop) return;
        setFleet(fleetBody.vehicles);
        setAlerts(alertBody.alerts);
        setStack(healthBody);
        setArchive(archiveBody.objects || []);
        setError("");
        const pairs = await Promise.all(
          fleetBody.vehicles.map(async (vehicle) => {
            const response = await fetch(`/api/vehicles/${vehicle.vehicle_id}/history?limit=180`);
            const body = await response.json();
            return [vehicle.vehicle_id, body.readings || []];
          })
        );
        if (stop) return;
        setHistory((previous) => {
          let next = previous;
          for (const [id, rows] of pairs) next = mergeHistory(next, id, rows);
          return next;
        });
      } catch {
        if (!stop) setError("Cannot reach the twin API. Start the backend, then the simulator.");
      }
    }

    const archiveTimer = setInterval(async () => {
      try {
        const response = await fetch("/api/archive?limit=6");
        if (response.ok) {
          const body = await response.json();
          if (!stop) setArchive(body.objects || []);
        }
      } catch {
        /* archive is optional for the live view */
      }
    }, 5000);
    load();
    return () => {
      stop = true;
      clearInterval(archiveTimer);
    };
  }, []);

  useEffect(() => {
    let socket;
    let timer;
    let stop = false;

    const connect = () => {
      if (stop) return;
      const protocol = window.location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${protocol}://${window.location.host}/ws`);
      socket.onopen = () => setLink("live");
      socket.onmessage = (event) => {
        let message;
        try {
          message = JSON.parse(event.data);
        } catch {
          return;
        }
        if (message.type === "snapshot") {
          setFleet(message.vehicles);
          return;
        }
        if (message.type !== "telemetry") return;
        const snapshot = message.snapshot;
        setFleet((current) => upsertFleet(current, snapshot));
        setHistory((current) => {
          const rows = current[snapshot.vehicle_id] || [];
          if (rows.some((row) => row.timestamp === snapshot.timestamp)) return current;
          return {
            ...current,
            [snapshot.vehicle_id]: [...rows, snapshot].slice(-180),
          };
        });
        if (message.alerts?.length) setAlerts((current) => mergeAlerts(current, message.alerts));
      };
      socket.onclose = () => {
        if (stop) return;
        setLink("reconnecting");
        timer = setTimeout(connect, 1000);
      };
    };

    connect();
    const ping = setInterval(() => {
      if (socket && socket.readyState === WebSocket.OPEN) socket.send("ping");
    }, 20000);
    return () => {
      stop = true;
      clearTimeout(timer);
      clearInterval(ping);
      socket?.close();
    };
  }, []);

  const vehicle = fleet.find((item) => item.vehicle_id === selected) || fleet[0];
  const latest = vehicle?.latest;
  const points = vehicle ? history[vehicle.vehicle_id] || [] : [];
  const tone = healthTone(latest?.health_score);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="mark">VT</span>
          <div>
            <strong>Vehicle Twin</strong>
            <p>Field telemetry console</p>
          </div>
        </div>
        <p className="stack">
          {stack
            ? `${labelStore(stack.store)} · ${labelCache(stack.cache)} · ${labelArchive(stack.archive)}`
            : "Checking stores"}
        </p>
        <div className={`link link-${link}`}>
          <span />
          {link}
        </div>
      </header>

      {error && <p className="banner">{error}</p>}

      <aside className="fleet">
        <p className="eyebrow">Fleet</p>
        {fleet.map((item) => {
          const state = healthTone(item.latest?.health_score);
          const active = vehicle?.vehicle_id === item.vehicle_id;
          return (
            <button
              key={item.vehicle_id}
              type="button"
              className={active ? "vehicle active" : "vehicle"}
              aria-pressed={active}
              onClick={() => setSelected(item.vehicle_id)}
            >
              <div className="vehicle-id">
                <span>{item.vehicle_id}</span>
                <i data-tone={state} />
              </div>
              <strong>{item.name}</strong>
              <em>{item.model}</em>
              <div className="vehicle-meta">
                <span>{number(item.latest?.speed_kmh)} km/h</span>
                <span>{number(item.latest?.engine_temp_c)} °C</span>
              </div>
            </button>
          );
        })}
      </aside>

      <main className="stage">
        {!latest && (
          <section className="twin empty-twin">
            <p className="eyebrow">Waiting</p>
            <h1>No samples yet</h1>
            <p>The simulator backfills a minute of history, then streams every second.</p>
          </section>
        )}
        {latest && (
          <section className="twin">
            <div className="twin-copy">
              <p className="eyebrow">{vehicle.powertrain === "ev" ? "Electric" : "Combustion"}</p>
              <h1>{vehicle.name}</h1>
              <p className="model">
                {vehicle.model} · {vehicle.vehicle_id} · {age(latest.timestamp, now)}
              </p>
              <p className="odometer">{odometer(latest.odometer_km)}</p>
            </div>
            <HealthRing score={latest.health_score} />
            <Chassis
              vehicleId={vehicle.vehicle_id}
              powertrain={vehicle.powertrain}
              brake={latest.brake_status}
              hot={latest.flags?.engine_temp_c === "critical" || latest.flags?.engine_temp_c === "warning"}
            />
            <div className="tiles">
              <Tile label={metricLabel(vehicle.powertrain, "speed_kmh")} value={number(latest.speed_kmh)} unit="km/h" />
              <Tile
                label={metricLabel(vehicle.powertrain, "engine_temp_c")}
                value={number(latest.engine_temp_c)}
                unit="°C"
                state={latest.flags?.engine_temp_c}
              />
              <Tile
                label={metricLabel(vehicle.powertrain, "battery_voltage")}
                value={number(latest.battery_voltage)}
                unit="V"
                state={latest.flags?.battery_voltage}
              />
              <Tile
                label={metricLabel(vehicle.powertrain, "fuel_level_pct")}
                value={number(latest.fuel_level_pct)}
                unit="%"
                state={latest.flags?.fuel_level_pct}
              />
              <Tile label="RPM" value={number(latest.rpm, 0)} unit="rpm" />
              <Tile label="Brake" value={latest.brake_status ? "ON" : "OFF"} state={latest.brake_status ? "warning" : undefined} />
            </div>
          </section>
        )}

        <section className="trends">
          {TRENDS.map((trend) => (
            <article key={trend.key} className="chart">
              <header>
                <h2>{vehicle ? metricLabel(vehicle.powertrain, trend.key) : "Signal"}</h2>
                <span>{metricUnit(trend.key)}</span>
              </header>
              {points.length === 0 ? (
                <p className="empty">Waiting for samples</p>
              ) : (
                <div className="chart-body">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={points} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                      <CartesianGrid stroke="#2c3428" vertical={false} />
                      <XAxis dataKey="timestamp" tickFormatter={clock} minTickGap={32} stroke="#8d977f" fontSize={11} />
                      <YAxis stroke="#8d977f" fontSize={11} width={40} domain={["auto", "auto"]} />
                      <Tooltip
                        labelFormatter={clock}
                        contentStyle={{ background: "#161b14", border: "1px solid #3a4434", borderRadius: 10 }}
                        formatter={(value) => [number(value), metricLabel(vehicle?.powertrain, trend.key)]}
                      />
                      <Line
                        type="monotone"
                        dataKey={trend.key}
                        stroke={trend.color}
                        dot={false}
                        strokeWidth={2}
                        isAnimationActive={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </article>
          ))}
        </section>
        <AgenticPanel />
      </main>

      <aside className="alerts">
        <p className="eyebrow">Health alerts</p>
        <p className="note">
          Thresholds watch temperature, voltage, and fuel. A rolling check also flags a sharp departure from the recent average.
        </p>
        {alerts.length === 0 && <p className="empty">No alerts yet.</p>}
        <ul>
          {alerts.map((alert) => (
            <li key={alert.alert_id} data-severity={alert.severity}>
              <div>
                <strong>{alert.vehicle_id}</strong>
                <span>{alert.severity}</span>
              </div>
              <p>{alert.message}</p>
              <time>{clock(alert.timestamp)}</time>
            </li>
          ))}
        </ul>
        <div className="archive">
          <p className="eyebrow">Raw archive</p>
          {archive.length === 0 && <p className="empty">No archived batches yet.</p>}
          {archive.map((key) => (
            <code key={key}>{key}</code>
          ))}
        </div>
      </aside>
    </div>
  );
}

function Tile({ label, value, unit, state }) {
  return (
    <div className="tile" data-state={state || "normal"}>
      <span>{label}</span>
      <strong>
        {value}
        {unit && <small>{unit}</small>}
      </strong>
    </div>
  );
}

function HealthRing({ score }) {
  const radius = 42;
  const circumference = 2 * Math.PI * radius;
  const tone = healthTone(score);
  const offset = circumference * (1 - Math.max(0, Math.min(100, score)) / 100);
  return (
    <svg className="ring" viewBox="0 0 120 120" aria-label={`Health ${score}`}>
      <circle className="ring-track" cx="60" cy="60" r={radius} />
      <circle
        className={`ring-value tone-${tone}`}
        cx="60"
        cy="60"
        r={radius}
        strokeDasharray={circumference}
        strokeDashoffset={offset}
      />
      <text x="60" y="58" textAnchor="middle" className="ring-score">
        {score}
      </text>
      <text x="60" y="76" textAnchor="middle" className="ring-label">
        HEALTH
      </text>
    </svg>
  );
}

function labelStore(value) {
  return value === "aws" ? "DynamoDB" : "Memory store";
}

function labelCache(value) {
  return value === "redis" ? "Redis" : "Memory cache";
}

function labelArchive(value) {
  return value === "s3" ? "S3" : "Memory archive";
}
