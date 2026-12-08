import { AlertTriangle, BadgeCheck, Bot, CircleHelp, ShieldAlert, Cog } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { sourceLabel } from "@/lib/format";
import type { Severity } from "@/lib/types";

const SEV: Record<string, string> = {
  high: "bg-red-50 text-red-700 border-red-200",
  medium: "bg-amber-50 text-amber-800 border-amber-200",
  low: "bg-slate-100 text-slate-600 border-slate-200",
  unknown: "bg-slate-50 text-slate-500 border-slate-200 border-dashed",
};

export function SeverityBadge({ severity, label }: { severity: Severity | string; label?: string }) {
  return (
    <Badge variant="outline" className={cn("capitalize", SEV[severity] ?? SEV.unknown)}>
      {label ?? severity}
    </Badge>
  );
}

export function RiskBadge({ risk }: { risk?: string | null }) {
  const r = risk ?? "unknown";
  return (
    <Badge variant="outline" className={cn("capitalize", SEV[r] ?? SEV.unknown)}>
      {r === "unknown" ? "Unknown" : `${r} risk`}
    </Badge>
  );
}

const SOURCE_STYLE: Record<string, string> = {
  register: "bg-sky-50 text-sky-700 border-sky-200",
  document: "bg-violet-50 text-violet-700 border-violet-200",
  code: "bg-emerald-50 text-emerald-700 border-emerald-200",
  sdk: "bg-orange-50 text-orange-700 border-orange-200",
};

export function SourceChip({ source }: { source: string }) {
  return (
    <Badge variant="outline" className={cn(SOURCE_STYLE[source] ?? "bg-slate-50 text-slate-600 border-slate-200")}>
      {sourceLabel(source)}
    </Badge>
  );
}

const STATUS_STYLE: Record<string, string> = {
  uploaded: "bg-slate-100 text-slate-600 border-slate-200",
  parsing: "bg-indigo-50 text-indigo-700 border-indigo-200",
  extracted: "bg-emerald-50 text-emerald-700 border-emerald-200",
  failed: "bg-red-50 text-red-700 border-red-200",
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  escalated: "bg-red-50 text-red-700 border-red-200",
  approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
  rejected: "bg-slate-100 text-slate-600 border-slate-200",
  edited: "bg-indigo-50 text-indigo-700 border-indigo-200",
  auto_accepted: "bg-slate-50 text-slate-600 border-slate-200",
  superseded: "bg-slate-50 text-slate-400 border-slate-200",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <Badge variant="outline" className={cn("capitalize", STATUS_STYLE[status] ?? STATUS_STYLE.uploaded)}>
      {status.replace(/_/g, " ")}
    </Badge>
  );
}

export function MethodBadge({ method }: { method?: string | null }) {
  if (!method) return null;
  const isRule = method === "rule";
  return (
    <Badge variant="outline" className={isRule ? "text-slate-600" : "border-indigo-200 bg-indigo-50 text-indigo-700"}>
      {isRule ? <Cog className="size-3" aria-hidden /> : <Bot className="size-3" aria-hidden />}
      {isRule ? "Rule" : "AI"}
    </Badge>
  );
}

export function VerifiedIcon({ verified }: { verified?: boolean | null }) {
  if (verified) {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-emerald-700">
        <BadgeCheck className="size-3.5" aria-hidden /> Verified quote
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs text-amber-700">
      <AlertTriangle className="size-3.5" aria-hidden /> Unverified quote
    </span>
  );
}

export function ConflictBadge() {
  return (
    <Badge variant="outline" className="border-amber-300 bg-amber-50 text-amber-800">
      <ShieldAlert className="size-3" aria-hidden /> Conflict
    </Badge>
  );
}

export function UnknownValue({ children }: { children?: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1 text-muted-foreground">
      <CircleHelp className="size-3.5" aria-hidden />
      {children ?? "Unknown"}
    </span>
  );
}

export function ConfidenceMeter({ value, className }: { value?: number | null; className?: string }) {
  if (value == null) return <span className="text-xs text-muted-foreground">n/a</span>;
  const p = Math.max(0, Math.min(1, value));
  const color = p >= 0.85 ? "bg-emerald-500" : p >= 0.6 ? "bg-indigo-500" : "bg-amber-500";
  return (
    <div
      className={cn("flex items-center gap-2", className)}
      role="meter"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(p * 100)}
      aria-label="Confidence"
    >
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-200">
        <div className={cn("h-full rounded-full", color)} style={{ width: `${p * 100}%` }} />
      </div>
      <span className="text-xs tabular-nums text-muted-foreground">{Math.round(p * 100)}%</span>
    </div>
  );
}
