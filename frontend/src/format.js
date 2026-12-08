export function number(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toFixed(digits);
}

export function clock(timestamp) {
  if (!timestamp) return "";
  return new Date(timestamp).toLocaleTimeString([], {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function age(timestamp, now) {
  if (!timestamp) return "no signal";
  const seconds = Math.max(0, Math.round((now - new Date(timestamp).getTime()) / 1000));
  if (seconds < 2) return "live";
  return `${seconds}s ago`;
}

export function odometer(value) {
  if (value === null || value === undefined) return "—";
  return `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 1 })} km`;
}

export function healthTone(score) {
  if (score === null || score === undefined) return "idle";
  if (score >= 85) return "ok";
  if (score >= 60) return "warn";
  return "hot";
}

export function metricLabel(powertrain, key) {
  const ev = powertrain === "ev";
  const labels = {
    speed_kmh: "Speed",
    engine_temp_c: ev ? "Inverter" : "Engine",
    battery_voltage: ev ? "Pack" : "Battery",
    fuel_level_pct: ev ? "State of charge" : "Fuel",
    rpm: "RPM",
    brake_status: "Brake",
  };
  return labels[key] || key;
}

export function metricUnit(key) {
  return {
    speed_kmh: "km/h",
    engine_temp_c: "°C",
    battery_voltage: "V",
    fuel_level_pct: "%",
    rpm: "rpm",
  }[key] || "";
}
