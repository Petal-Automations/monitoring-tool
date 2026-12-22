export function Logo() {
  return (
    <span className="inline-flex items-center gap-2 text-lg font-semibold tracking-tight">
      <svg viewBox="0 0 28 28" aria-hidden className="size-7">
        <rect width="28" height="28" rx="7" className="fill-brand" />
        <path
          d="M5 15h4l3-7 4 12 3-8 1.5 3H23"
          fill="none"
          stroke="white"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      WorkPulse AI
    </span>
  );
}
