export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden>
      <defs>
        <linearGradient id="orbit-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7c6cf6" />
          <stop offset="1" stopColor="#38bdf8" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="#0b0b10" />
      <circle cx="32" cy="32" r="11" fill="url(#orbit-g)" />
      <ellipse cx="32" cy="32" rx="24" ry="9" fill="none" stroke="url(#orbit-g)" strokeWidth="3" transform="rotate(-28 32 32)" />
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-2.5">
      <Logo />
      <span className="text-[15px] font-semibold tracking-tight">Orbit</span>
    </span>
  );
}
