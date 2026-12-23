import { cn } from "@/lib/utils";

export function Logo({ onDeep }: { onDeep?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5 whitespace-nowrap text-lg font-semibold tracking-tight">
      <svg viewBox="0 0 28 28" aria-hidden className="size-8">
        <rect
          width="28"
          height="28"
          rx="8"
          className={cn(onDeep ? "fill-deep-accent" : "fill-brand")}
        />
        <path
          d="M5 15h4l3-7 4 12 3-8 1.5 3H23"
          fill="none"
          className={cn(onDeep ? "stroke-deep" : "stroke-on-brand")}
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      WorkPulse AI
    </span>
  );
}
