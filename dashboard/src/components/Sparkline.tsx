import { useId } from "react";

export function Sparkline({
  data,
  max = 100,
  warn = false,
  height = 30,
}: {
  data: number[];
  max?: number;
  warn?: boolean;
  height?: number;
}) {
  const gradId = useId();
  const width = 140;
  const samples = data.length >= 2 ? data : [data[0] ?? 0, data[0] ?? 0];
  const padY = 3;
  const usableH = height - padY * 2;

  const pts = samples.map((v, i) => {
    const x = (i / (samples.length - 1)) * width;
    const clamped = Math.max(0, Math.min(max, v));
    const y = height - padY - (clamped / max) * usableH;
    return [x, y] as const;
  });

  const linePath = pts.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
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
      <path d={areaPath} fill={`url(#${gradId})`} />
      <path d={linePath} fill="none" stroke={color} strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={lastX} cy={lastY} r="2.4" fill={color} />
    </svg>
  );
}
