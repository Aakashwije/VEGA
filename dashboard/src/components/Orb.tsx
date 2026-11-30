import { useEffect, useRef } from "react";
import type { OrbState } from "../vega";

interface Palette {
  r: number;
  g: number;
  b: number;
  accentR: number;
  accentG: number;
  accentB: number;
  speed: number;
  pulseAmp: number;
  waveIntensity: number;
  arcSpeed: number;
}

const PALETTES: Record<OrbState, Palette> = {
  idle: {
    r: 124, g: 196, b: 255,
    accentR: 175, accentG: 222, accentB: 255,
    speed: 0.45, pulseAmp: 0.04, waveIntensity: 0.08, arcSpeed: 0.35,
  },
  thinking: {
    r: 92, g: 186, b: 255,
    accentR: 150, accentG: 226, accentB: 255,
    speed: 1.5, pulseAmp: 0.07, waveIntensity: 0.2, arcSpeed: 2.2,
  },
  deep: {
    r: 255, g: 184, b: 107,
    accentR: 255, accentG: 215, accentB: 155,
    speed: 1.35, pulseAmp: 0.08, waveIntensity: 0.25, arcSpeed: 1.9,
  },
  listening: {
    r: 72, g: 232, b: 255,
    accentR: 165, accentG: 250, accentB: 255,
    speed: 2.1, pulseAmp: 0.11, waveIntensity: 0.72, arcSpeed: 1.4,
  },
  speaking: {
    r: 124, g: 196, b: 255,
    accentR: 186, accentG: 164, accentB: 255,
    speed: 2.6, pulseAmp: 0.13, waveIntensity: 0.88, arcSpeed: 1.6,
  },
  offline: {
    r: 110, g: 124, b: 148,
    accentR: 220, accentG: 122, accentB: 128,
    speed: 0.12, pulseAmp: 0.015, waveIntensity: 0, arcSpeed: 0.08,
  },
};

const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

export function LivingOrb({
  state,
  size = 64,
  onClick,
  title,
  interactive = false,
}: {
  state: OrbState;
  size?: number;
  onClick?: () => void;
  title?: string;
  interactive?: boolean;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef<OrbState>(state);
  stateRef.current = state;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const cur: Palette = { ...PALETTES[stateRef.current] };
    let raf = 0;
    let phase = 0;
    let arcAngle = 0;
    let lastTs = performance.now();

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - lastTs) / 1000);
      lastTs = now;

      const target = PALETTES[stateRef.current];
      const blend = reduced ? 1 : 1 - Math.exp(-dt * 5.5);
      cur.r = lerp(cur.r, target.r, blend);
      cur.g = lerp(cur.g, target.g, blend);
      cur.b = lerp(cur.b, target.b, blend);
      cur.accentR = lerp(cur.accentR, target.accentR, blend);
      cur.accentG = lerp(cur.accentG, target.accentG, blend);
      cur.accentB = lerp(cur.accentB, target.accentB, blend);
      cur.speed = lerp(cur.speed, target.speed, blend);
      cur.pulseAmp = lerp(cur.pulseAmp, target.pulseAmp, blend);
      cur.waveIntensity = lerp(cur.waveIntensity, target.waveIntensity, blend);
      cur.arcSpeed = lerp(cur.arcSpeed, target.arcSpeed, blend);

      if (!reduced) {
        phase += dt * cur.speed * 2.1;
        arcAngle += dt * cur.arcSpeed * 1.4;
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, size, size);

      const cx = size / 2;
      const cy = size / 2;
      const baseR = size * 0.36;
      const breath = 1 + Math.sin(phase) * cur.pulseAmp;
      const rgb = `${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(cur.b)}`;
      const acc = `${Math.round(cur.accentR)}, ${Math.round(cur.accentG)}, ${Math.round(cur.accentB)}`;

      // 1. Outer ambient bloom
      const bloomR = size * 0.49 * breath;
      const bloom = ctx.createRadialGradient(cx, cy, baseR * 0.15, cx, cy, bloomR);
      bloom.addColorStop(0, `rgba(${rgb}, ${stateRef.current === "offline" ? 0.2 : 0.48})`);
      bloom.addColorStop(0.5, `rgba(${acc}, ${stateRef.current === "offline" ? 0.06 : 0.14})`);
      bloom.addColorStop(1, `rgba(${rgb}, 0)`);
      ctx.fillStyle = bloom;
      ctx.beginPath();
      ctx.arc(cx, cy, bloomR, 0, Math.PI * 2);
      ctx.fill();

      // 2. Acoustic / Voice waveform rings when listening or speaking
      if (cur.waveIntensity > 0.04) {
        for (let ring = 0; ring < 2; ring++) {
          const ringProgress = ((phase * 0.45 + ring * 0.5) % 1);
          const ringR = baseR * (0.95 + ringProgress * 0.42);
          const alpha = (1 - ringProgress) * 0.42 * cur.waveIntensity;
          ctx.beginPath();
          const steps = 48;
          for (let i = 0; i <= steps; i++) {
            const a = (i / steps) * Math.PI * 2;
            const mod =
              Math.sin(a * 6 + phase * 3.1 + ring * 1.7) * 0.5 +
              Math.cos(a * 10 - phase * 2.4) * 0.5;
            const r = ringR + mod * (size * 0.028 * cur.waveIntensity);
            const x = cx + Math.cos(a) * r;
            const y = cy + Math.sin(a) * r;
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          }
          ctx.closePath();
          ctx.strokeStyle = `rgba(${acc}, ${alpha.toFixed(3)})`;
          ctx.lineWidth = Math.max(1, size * 0.015);
          ctx.stroke();
        }
      }

      // 3. Telemetry tick ring (subtle outer precision marks on larger sizes)
      const outerR = baseR * 1.08;
      const tickCount = size >= 110 ? 36 : 20;
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-arcAngle * 0.22);
      for (let i = 0; i < tickCount; i++) {
        const a = (i / tickCount) * Math.PI * 2;
        const major = i % 4 === 0;
        const len = major ? size * 0.04 : size * 0.02;
        ctx.beginPath();
        ctx.moveTo(Math.cos(a) * (outerR - len), Math.sin(a) * (outerR - len));
        ctx.lineTo(Math.cos(a) * outerR, Math.sin(a) * outerR);
        ctx.strokeStyle = `rgba(${rgb}, ${major ? 0.42 : 0.18})`;
        ctx.lineWidth = Math.max(1, size * 0.011);
        ctx.stroke();
      }
      ctx.restore();

      // 4. Primary inner orbital ring
      ctx.beginPath();
      ctx.arc(cx, cy, baseR * 0.88 * breath, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(${rgb}, ${stateRef.current === "offline" ? 0.25 : 0.46})`;
      ctx.lineWidth = Math.max(1.2, size * 0.018);
      ctx.stroke();

      // 5. Rotating energy sweep arc
      const sweepLen =
        stateRef.current === "thinking" || stateRef.current === "deep"
          ? Math.PI * 0.85
          : stateRef.current === "listening" || stateRef.current === "speaking"
            ? Math.PI * 1.15
            : Math.PI * 0.45;
      ctx.beginPath();
      ctx.arc(cx, cy, baseR * 0.88 * breath, arcAngle, arcAngle + sweepLen);
      ctx.strokeStyle = `rgba(${acc}, ${stateRef.current === "offline" ? 0.2 : 0.92})`;
      ctx.lineWidth = Math.max(1.8, size * 0.028);
      ctx.lineCap = "round";
      ctx.stroke();

      // Orbiting satellite node on the arc head
      const headX = cx + Math.cos(arcAngle + sweepLen) * baseR * 0.88 * breath;
      const headY = cy + Math.sin(arcAngle + sweepLen) * baseR * 0.88 * breath;
      ctx.beginPath();
      ctx.arc(headX, headY, Math.max(2, size * 0.032), 0, Math.PI * 2);
      ctx.fillStyle = `rgba(${acc}, ${stateRef.current === "offline" ? 0.35 : 0.98})`;
      ctx.fill();

      // 6. Core glass sphere highlight
      const coreR = baseR * 0.56 * breath;
      const coreGrad = ctx.createRadialGradient(
        cx - coreR * 0.25,
        cy - coreR * 0.28,
        coreR * 0.05,
        cx,
        cy,
        coreR,
      );
      coreGrad.addColorStop(0, `rgba(255, 255, 255, ${stateRef.current === "offline" ? 0.14 : 0.34})`);
      coreGrad.addColorStop(0.55, `rgba(${rgb}, ${stateRef.current === "offline" ? 0.1 : 0.24})`);
      coreGrad.addColorStop(1, `rgba(${rgb}, 0.02)`);
      ctx.fillStyle = coreGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, coreR, 0, Math.PI * 2);
      ctx.fill();

      ctx.restore();

      if (!reduced) {
        raf = requestAnimationFrame(draw);
      }
    };

    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size, state]);

  const inner = (
    <>
      <canvas ref={canvasRef} style={{ width: size, height: size }} className="living-orb-canvas" />
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        className={`living-orb-star state-${state}`}
        aria-hidden="true"
      >
        <path
          d="M32 15 C32.8 26.2 37.8 31.2 49 32 C37.8 32.8 32.8 37.8 32 49 C31.2 37.8 26.2 32.8 15 32 C26.2 31.2 31.2 26.2 32 15 Z"
          fill="#EEF6FF"
        />
      </svg>
    </>
  );

  if (interactive || onClick) {
    return (
      <button
        type="button"
        className={`living-orb clickable state-${state}`}
        style={{ width: size, height: size }}
        onClick={onClick}
        title={title ?? "Open Voice Focus HUD (⌥Space)"}
        aria-label={title ?? "Open Voice Focus HUD"}
      >
        {inner}
      </button>
    );
  }

  return (
    <div className={`living-orb state-${state}`} style={{ width: size, height: size }} aria-hidden="true">
      {inner}
    </div>
  );
}
