export function Logo({ className = "" }: { className?: string }) {
  return (
    <div className={`flex items-center gap-2 ${className}`}>
      <div className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground" aria-hidden>
        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M5 6h14M12 6v13" />
        </svg>
      </div>
      <div className="leading-tight">
        <div className="text-sm font-semibold">AI Governance</div>
        <div className="text-[11px] text-muted-foreground">Policy and risk review</div>
      </div>
    </div>
  );
}
