import type { ReactNode } from "react";
import type { OrbState } from "../vega";

const STAR = "M32 3 C33.6 23.5 40.5 30.4 61 32 C40.5 33.6 33.6 40.5 32 61 C30.4 40.5 23.5 33.6 3 32 C23.5 30.4 30.4 23.5 32 3 Z";

export function Logo({ size = 30, bg = "#07090F" }: { size?: number; bg?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r="21" fill="none" stroke="#7CC4FF" strokeWidth="3" />
      <path d={STAR} fill="#EAF4FF" stroke={bg} strokeWidth="4" paintOrder="stroke" />
      <circle cx="46.85" cy="17.15" r="3" fill="#7CC4FF" stroke={bg} strokeWidth="2.5" paintOrder="stroke" />
    </svg>
  );
}

export function Orb({ state, size = 64 }: { state: OrbState; size?: number }) {
  return (
    <div className={`orb ${state}`} style={{ width: size, height: size }} aria-hidden="true">
      <div className="glow" />
      <div className="spin" />
      <div className="ring" />
      <svg width={size} height={size} viewBox="0 0 64 64">
        <path d="M32 14 C32.8 26 38 31.2 50 32 C38 32.8 32.8 38 32 50 C31.2 38 26 32.8 14 32 C26 31.2 31.2 26 32 14 Z" fill="#EAF4FF" />
      </svg>
    </div>
  );
}

function Svg({ children, size = 18 }: { children: ReactNode; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

export const Icon = {
  home: () => <Svg><path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z" /></Svg>,
  chat: () => <Svg><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" /></Svg>,
  memory: () => <Svg><path d="M12 3a6 6 0 0 0-6 6c0 2.2 1.2 3.6 2 4.5V17h8v-3.5c.8-.9 2-2.3 2-4.5a6 6 0 0 0-6-6z" /><path d="M9 21h6" /></Svg>,
  skills: () => <Svg><path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z" /></Svg>,
  mic: ({ size = 18 }: { size?: number }) => <Svg size={size}><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></Svg>,
  send: () => <Svg><path d="M5 12h14M13 6l6 6-6 6" /></Svg>,
  check: () => <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#7CC4FF" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10" /></svg>,
  trash: () => <Svg size={16}><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></Svg>,
  lock: () => <Svg size={16}><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></Svg>,
};
