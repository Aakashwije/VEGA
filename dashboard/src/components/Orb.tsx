import { useEffect, useId, useRef } from "react";
import type { OrbState, Route } from "../vega";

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
  particleSpeed: number;
}

const PALETTES: Record<OrbState, Palette> = {
  idle: {
    r: 124, g: 196, b: 255,
    accentR: 175, accentG: 224, accentB: 255,
    speed: 0.5, pulseAmp: 0.038, waveIntensity: 0.06, arcSpeed: 0.36, particleSpeed: 0.25,
  },
  thinking: {
    r: 86, g: 186, b: 255,
    accentR: 152, accentG: 228, accentB: 255,
    speed: 1.65, pulseAmp: 0.068, waveIntensity: 0.22, arcSpeed: 2.35, particleSpeed: 1.4,
  },
  deep: {
    r: 255, g: 184, b: 107,
    accentR: 255, accentG: 222, accentB: 162,
    speed: 1.45, pulseAmp: 0.075, waveIntensity: 0.28, arcSpeed: 2.0, particleSpeed: 1.25,
  },
  listening: {
    r: 68, g: 234, b: 255,
    accentR: 168, accentG: 252, accentB: 255,
    speed: 2.25, pulseAmp: 0.1, waveIntensity: 0.82, arcSpeed: 1.55, particleSpeed: 1.6,
  },
  speaking: {
    r: 132, g: 196, b: 255,
    accentR: 194, accentG: 168, accentB: 255,
    speed: 2.75, pulseAmp: 0.115, waveIntensity: 0.96, arcSpeed: 1.75, particleSpeed: 1.85,
  },
  offline: {
    r: 108, g: 122, b: 146,
    accentR: 224, accentG: 120, accentB: 126,
    speed: 0.12, pulseAmp: 0.014, waveIntensity: 0, arcSpeed: 0.08, particleSpeed: 0.05,
  },
};

const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

interface Particle {
  angle: number;
  radiusMul: number;
  sizeMul: number;
  speedMul: number;
  phase: number;
}

const PARTICLES: Particle[] = Array.from({ length: 12 }, (_, i) => ({
  angle: (i / 12) * Math.PI * 2,
  radiusMul: 0.72 + (i % 4) * 0.11,
  sizeMul: 0.013 + (i % 3) * 0.005,
  speedMul: (i % 2 === 0 ? 1 : -0.8) * (0.65 + (i % 5) * 0.16),
  phase: i * 1.13,
}));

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
  const starGradId = useId();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef<OrbState>(state);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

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
    let gyroAngle = 0;
    let lastTs = performance.now();

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - lastTs) / 1000);
      lastTs = now;

      const target = PALETTES[stateRef.current];
      const blend = reduced ? 1 : 1 - Math.exp(-dt * 5.2);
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
      cur.particleSpeed = lerp(cur.particleSpeed, target.particleSpeed, blend);

      if (!reduced) {
        phase += dt * cur.speed * 2.1;
        arcAngle += dt * cur.arcSpeed * 1.4;
        gyroAngle += dt * (0.45 + cur.particleSpeed * 0.55);
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, size, size);

      const cx = size / 2;
      const cy = size / 2;
      const baseR = size * 0.35;
      const breath = 1 + Math.sin(phase) * cur.pulseAmp;
      const rgb = `${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(cur.b)}`;
      const acc = `${Math.round(cur.accentR)}, ${Math.round(cur.accentG)}, ${Math.round(cur.accentB)}`;
      const offline = stateRef.current === "offline";

      // 1. Multi-layered volumetric nebula bloom
      const bloomR = size * 0.495 * breath;
      const bloom = ctx.createRadialGradient(cx, cy, baseR * 0.1, cx, cy, bloomR);
      bloom.addColorStop(0, `rgba(${acc}, ${offline ? 0.16 : 0.52})`);
      bloom.addColorStop(0.42, `rgba(${rgb}, ${offline ? 0.06 : 0.2})`);
      bloom.addColorStop(0.75, `rgba(${rgb}, ${offline ? 0.02 : 0.05})`);
      bloom.addColorStop(1, `rgba(${rgb}, 0)`);
      ctx.fillStyle = bloom;
      ctx.beginPath();
      ctx.arc(cx, cy, bloomR, 0, Math.PI * 2);
      ctx.fill();

      // 2. 3D-feel dual-axis precessing gyroscopic orbits
      const drawGyro = (tilt: number, squash: number, alpha: number, dash: number[]) => {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(tilt);
        ctx.scale(1, squash);
        ctx.beginPath();
        ctx.arc(0, 0, baseR * 1.04 * breath, 0, Math.PI * 2);
        ctx.setLineDash(dash);
        ctx.strokeStyle = `rgba(${acc}, ${offline ? alpha * 0.35 : alpha})`;
        ctx.lineWidth = Math.max(0.85, size * 0.011);
        ctx.stroke();
        ctx.restore();
      };
      drawGyro(gyroAngle * 0.55, 0.44, 0.34, []);
      drawGyro(-gyroAngle * 0.42 + Math.PI / 3, 0.48, 0.24, [size * 0.04, size * 0.03]);

      // 3. Radial acoustic spectrum bars during listening / speaking
      if (cur.waveIntensity > 0.08 && size >= 52) {
        const barCount = size >= 120 ? 48 : 28;
        const innerR = baseR * 0.94 * breath;
        for (let i = 0; i < barCount; i++) {
          const a = (i / barCount) * Math.PI * 2 + phase * 0.15;
          const harm =
            0.5 +
            0.3 * Math.sin(a * 5 + phase * 3.8) +
            0.2 * Math.cos(a * 9 - phase * 2.9);
          const barLen = size * (0.016 + 0.075 * cur.waveIntensity * Math.max(0.15, harm));
          const x1 = cx + Math.cos(a) * innerR;
          const y1 = cy + Math.sin(a) * innerR;
          const x2 = cx + Math.cos(a) * (innerR + barLen);
          const y2 = cy + Math.sin(a) * (innerR + barLen);
          ctx.beginPath();
          ctx.moveTo(x1, y1);
          ctx.lineTo(x2, y2);
          ctx.strokeStyle = `rgba(${acc}, ${(0.18 + 0.55 * cur.waveIntensity * harm).toFixed(3)})`;
          ctx.lineWidth = Math.max(1.2, size * 0.014);
          ctx.lineCap = "round";
          ctx.stroke();
        }
      }

      // 4. Precision outer telemetry tick ring
      const outerR = baseR * 1.13;
      const tickCount = size >= 120 ? 40 : 24;
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-arcAngle * 0.18);
      for (let i = 0; i < tickCount; i++) {
        const a = (i / tickCount) * Math.PI * 2;
        const major = i % 5 === 0;
        const len = major ? size * 0.038 : size * 0.018;
        ctx.beginPath();
        ctx.moveTo(Math.cos(a) * (outerR - len), Math.sin(a) * (outerR - len));
        ctx.lineTo(Math.cos(a) * outerR, Math.sin(a) * outerR);
        ctx.strokeStyle = `rgba(${rgb}, ${offline ? 0.14 : major ? 0.45 : 0.18})`;
        ctx.lineWidth = Math.max(0.9, size * 0.009);
        ctx.stroke();
      }
      ctx.restore();

      // 5. Primary inner orbital track
      ctx.beginPath();
      ctx.arc(cx, cy, baseR * 0.86 * breath, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(${rgb}, ${offline ? 0.24 : 0.44})`;
      ctx.lineWidth = Math.max(1.2, size * 0.016);
      ctx.stroke();

      // 6. Luminous rotating energy sweep arc + orbiting satellite
      const sweepLen =
        stateRef.current === "thinking" || stateRef.current === "deep"
          ? Math.PI * 0.92
          : stateRef.current === "listening" || stateRef.current === "speaking"
            ? Math.PI * 1.25
            : Math.PI * 0.52;
      ctx.beginPath();
      ctx.arc(cx, cy, baseR * 0.86 * breath, arcAngle, arcAngle + sweepLen);
      ctx.strokeStyle = `rgba(${acc}, ${offline ? 0.22 : 0.94})`;
      ctx.lineWidth = Math.max(1.8, size * 0.024);
      ctx.lineCap = "round";
      ctx.stroke();

      const headX = cx + Math.cos(arcAngle + sweepLen) * baseR * 0.86 * breath;
      const headY = cy + Math.sin(arcAngle + sweepLen) * baseR * 0.86 * breath;
      ctx.beginPath();
      ctx.arc(headX, headY, Math.max(2, size * 0.028), 0, Math.PI * 2);
      ctx.fillStyle = `rgba(255, 255, 255, ${offline ? 0.35 : 0.96})`;
      ctx.fill();

      // 7. Drifting starlight motes on larger sizes
      if (!offline && size >= 56) {
        const count = size >= 120 ? PARTICLES.length : 6;
        for (let i = 0; i < count; i++) {
          const p = PARTICLES[i];
          const a = p.angle + gyroAngle * p.speedMul;
          const wobble = Math.sin(phase * 1.2 + p.phase) * size * 0.025;
          const r = baseR * p.radiusMul + wobble;
          const px = cx + Math.cos(a) * r;
          const py = cy + Math.sin(a) * r;
          const alpha = 0.28 + 0.45 * (0.5 + 0.5 * Math.sin(phase * 1.6 + p.phase));
          ctx.beginPath();
          ctx.arc(px, py, Math.max(1, size * p.sizeMul), 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${acc}, ${alpha.toFixed(2)})`;
          ctx.fill();
        }
      }

      // 8. Inner glass sphere core
      const coreR = baseR * 0.56 * breath;
      const coreGrad = ctx.createRadialGradient(
        cx - coreR * 0.28,
        cy - coreR * 0.3,
        coreR * 0.06,
        cx,
        cy,
        coreR,
      );
      coreGrad.addColorStop(0, `rgba(255, 255, 255, ${offline ? 0.14 : 0.42})`);
      coreGrad.addColorStop(0.55, `rgba(${rgb}, ${offline ? 0.08 : 0.26})`);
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

  const starTint = state === "deep" ? "#FFE7C7" : state === "listening" ? "#D6FBFF" : "#EAF5FF";
  const starEdge = state === "deep" ? "#FFB86B" : state === "listening" ? "#54E8FF" : "#7CC4FF";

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
        <defs>
          <radialGradient id={starGradId} cx="45%" cy="40%" r="65%">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="68%" stopColor={starTint} />
            <stop offset="100%" stopColor={starEdge} />
          </radialGradient>
        </defs>
        <path
          d="M32 15 C32.8 26.2 37.8 31.2 49 32 C37.8 32.8 32.8 37.8 32 49 C31.2 37.8 26.2 32.8 15 32 C26.2 31.2 31.2 26.2 32 15 Z"
          fill={`url(#${starGradId})`}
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

/** Crisp miniature starlight emblem for assistant messages in the conversation stream. */
export function VegaAvatar({ route, streaming }: { route?: Route; streaming?: boolean }) {
  const isCloud = route === "cloud";
  return (
    <span className={`vega-avatar ${isCloud ? "cloud" : "local"} ${streaming ? "streaming" : ""}`} aria-hidden="true">
      <svg width="16" height="16" viewBox="0 0 64 64">
        <path
          d="M32 10 C33.2 25 39 30.8 54 32 C39 33.2 33.2 39 32 54 C30.8 39 25 33.2 10 32 C25 30.8 30.8 25 32 10 Z"
          fill="currentColor"
        />
      </svg>
    </span>
  );
}

/** Animated 5-bar soundwave indicator for active voice / thinking states. */
export function Soundwave({ active, tone = "blue" }: { active: boolean; tone?: "blue" | "ember" | "cyan" }) {
  if (!active) return null;
  return (
    <span className={`soundwave tone-${tone}`} aria-hidden="true">
      <i />
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}
