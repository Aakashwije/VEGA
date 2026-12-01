import { useId } from "react";

export function Sparkline({
  data,
  max = 100,
  warn = false,
  height = 36,
}: {
  data: number[];
  max?: number;
  warn?: boolean;
  height?: number;
}) {
  const gradId = useId();
  const width = 148;
  const samples = data.length >= 2 ? data : [data[0] ?? 0, data[0] ?? 0];
  const padY = 4;
  const usableH = height - padY * 2;

  const pts = samples.map((v, i) => {
    const x = (i / (samples.length - 1)) * width;
    const clamped = Math.max(0, Math.min(max, v));
    const y = height - padY - (clamped / max) * usableH;
    return [x, y] as const;
  });

  // Smooth cubic bezier curve through points
  let linePath = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1];
    const [x1, y1] = pts[i];
    const mx = ((x0 + x1) / 2).toFixed(1);
    linePath += ` C${mx},${y0.toFixed(1)} ${mx},${y1.toFixed(1)} ${x1.toFixed(1)},${y1.toFixed(1)}`;
  }

  const areaPath = `${linePath} L${width},${height} L0,${height} Z`;
  const [lastX, lastY] = pts[pts.length - 1];
  const color = warn ? "#FFB86B" : "#7CC4FF";

  return (
    <svg
      className="sparkline"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      height={height}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.34" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      {/* Subtle telemetry gridlines */}
      <line x1="0" y1={height * 0.35} x2={width} y2={height * 0.35} stroke="rgba(148,174,218,0.08)" strokeDasharray="2 3" />
      <line x1="0" y1={height * 0.7} x2={width} y2={height * 0.7} stroke="rgba(148,174,218,0.08)" strokeDasharray="2 3" />
      <path d={areaPath} fill={`url(#${gradId})`} />
      <path d={linePath} fill="none" stroke={color} strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={lastX} cy={lastY} r="4.5" fill={color} fillOpacity="0.24" />
      <circle cx={lastX} cy={lastY} r="2.2" fill={color} />
    </svg>
  );
}

/** Crisp SVG donut ring for Local vs Cloud routing ratio. */
export function DonutRing({
  localPct,
  size = 56,
}: {
  localPct: number;
  size?: number;
}) {
  const stroke = 5.5;
  const r = (size - stroke) / 2;
  const circ = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, localPct));
  const localLen = (clamped / 100) * circ;
  const cloudLen = circ - localLen;

  return (
    <div className="donut-wrap" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke="rgba(255,255,255,0.07)"
          strokeWidth={stroke}
        />
        {cloudLen > 0.5 && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke="#FFB86B"
            strokeWidth={stroke}
            strokeDasharray={`${cloudLen} ${circ}`}
            strokeDashoffset={-localLen}
            strokeLinecap="round"
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        )}
        {localLen > 0.5 && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke="#7CC4FF"
            strokeWidth={stroke}
            strokeDasharray={`${localLen} ${circ}`}
            strokeLinecap="round"
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        )}
      </svg>
      <span className="donut-val mono">{clamped}%</span>
    </div>
  );
}
