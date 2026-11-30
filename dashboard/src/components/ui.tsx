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
