const KINDS = {
  "VT-101": "sedan",
  "VT-204": "suv",
  "VT-318": "ev",
  "VT-427": "truck",
};

function Wheel({ cx, color }) {
  return (
    <g>
      <circle cx={cx} cy="116" r="16" fill="#10140e" stroke={color} strokeWidth="4" />
      <circle cx={cx} cy="116" r="4" fill={color} />
    </g>
  );
}

export default function Chassis({ vehicleId, powertrain, brake, hot }) {
  const kind = KINDS[vehicleId] || (powertrain === "ev" ? "ev" : "sedan");
  const tone = hot ? "#ff6b3d" : "#d7f26a";
  const lamp = brake ? "#ff4d3a" : "#5a4038";

  return (
    <svg className="chassis" viewBox="0 0 360 150" role="img" aria-label="Vehicle twin schematic">
      <line x1="16" y1="132" x2="344" y2="132" stroke="#343b2c" strokeWidth="2" />
      {kind === "truck" && (
        <>
          <rect x="28" y="58" width="92" height="58" rx="8" fill={tone} />
          <rect x="40" y="66" width="46" height="24" rx="4" fill="#12160f" />
          <rect x="124" y="78" width="196" height="38" rx="4" fill="#2a3324" stroke={tone} />
        </>
      )}
      {kind === "suv" && (
        <>
          <rect x="36" y="70" width="286" height="46" rx="12" fill={tone} />
          <rect x="108" y="40" width="156" height="38" rx="10" fill={tone} />
          <rect x="122" y="48" width="58" height="20" rx="3" fill="#12160f" />
          <rect x="188" y="48" width="58" height="20" rx="3" fill="#12160f" />
        </>
      )}
      {(kind === "sedan" || kind === "ev") && (
        <>
          <path
            d="M48 112 H300 Q328 112 328 92 V86 Q328 74 300 74 H232 L206 48 H132 L108 74 H58 Q36 74 36 96 V100 Q36 112 48 112 Z"
            fill={tone}
          />
          <path d="M118 74 L136 54 H198 L216 74 Z" fill="#12160f" />
        </>
      )}
      {kind === "ev" && <rect x="108" y="100" width="132" height="7" rx="2" fill="#8fd0ff" />}
      <circle cx="312" cy="70" r="5" fill={lamp} />
      <circle cx="326" cy="70" r="5" fill={lamp} />
      <Wheel cx={kind === "truck" ? 70 : 86} color={tone} />
      <Wheel cx={kind === "truck" ? 274 : 276} color={tone} />
    </svg>
  );
}
