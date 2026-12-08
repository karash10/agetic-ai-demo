"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, CheckCircle2, EyeOff, Loader2, Play, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { ErrorState, EmptyState, Gated, PageHeader, TimeAgo } from "@/components/app/common";
import { REVIEWS_CHANGED } from "@/components/app/app-shell";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { can, READ_ONLY_REASON } from "@/lib/permissions";
import { humanAction, num, pct, SOURCE_LABELS, SOURCE_ORDER } from "@/lib/format";
import { notifyError } from "@/lib/notify";
import type { CheckSummary, DashboardData } from "@/lib/types";

function Segments({ parts, label }: { parts: { key: string; value: number; color: string; name: string }[]; label: string }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  return (
    <div>
      <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-100" role="img" aria-label={label}>
        {total > 0 &&
          parts.map((p) => p.value > 0 && <div key={p.key} className={p.color} style={{ width: `${(p.value / total) * 100}%` }} />)}
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {parts.map((p) => (
          <li key={p.key} className="flex items-center gap-1.5">
            <span className={`inline-block size-2 rounded-full ${p.color}`} aria-hidden />
            {p.name} {p.value}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Kpi({ title, value, sub, children }: { title: string; value: React.ReactNode; sub?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="text-3xl font-semibold tabular-nums">{value}</div>
        {sub && <div className="text-xs text-muted-foreground">{sub}</div>}
        {children}
      </CardContent>
    </Card>
  );
}

function CheckResultBody({ s }: { s: CheckSummary }) {
  const newBy = (s.new && typeof s.new === "object" ? (s.new as Record<string, number>) : {}) ?? {};
  const entries = Object.entries(newBy);
  const newTotal = entries.reduce((a, [, v]) => a + (Number(v) || 0), 0);
  return (
    <div className="space-y-3 text-sm">
      <p>
        Checked {num(s.systems as number)} systems and found {num(s.findings as number)} findings in total.
      </p>
      <dl className="grid grid-cols-3 gap-3 text-center">
        <div className="rounded-lg border p-3">
          <dt className="text-xs text-muted-foreground">New</dt>
          <dd className="text-2xl font-semibold">{newTotal}</dd>
        </div>
        <div className="rounded-lg border p-3">
          <dt className="text-xs text-muted-foreground">Unchanged</dt>
          <dd className="text-2xl font-semibold">{num(s.unchanged as number)}</dd>
        </div>
        <div className="rounded-lg border p-3">
          <dt className="text-xs text-muted-foreground">Superseded</dt>
          <dd className="text-2xl font-semibold">{num(s.superseded as number)}</dd>
        </div>
      </dl>
      {entries.length > 0 && (
        <p className="text-muted-foreground">
          New findings by status: {entries.map(([k, v]) => `${v} ${k.replace(/_/g, " ")}`).join(", ")}.
        </p>
      )}
    </div>
  );
}

export default function DashboardPage() {
  const { user } = useAuth();
  const perms = can(user?.role);
  const { data, error, loading, refetch } = useApi<DashboardData>("/dashboard");
  const [useLlm, setUseLlm] = React.useState(true);
  const [running, setRunning] = React.useState(false);
  const [result, setResult] = React.useState<CheckSummary | null>(null);

  async function runCheck() {
    setRunning(true);
    try {
      const s = await api<CheckSummary>("/checks/run", { method: "POST", query: { use_llm: useLlm } });
      setResult(s);
      toast.success("Governance check complete");
      window.dispatchEvent(new Event(REVIEWS_CHANGED));
      await refetch();
    } catch (e) {
      notifyError(e, "Check could not be completed");
    } finally {
      setRunning(false);
    }
  }

  const header = (
    <PageHeader
      title="Dashboard"
      description="A live picture of the AI systems in your organisation and what needs attention."
      actions={
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex items-center gap-2">
            <Switch id="use-llm" checked={useLlm} onCheckedChange={setUseLlm} disabled={running || !perms.write} />
            <Label htmlFor="use-llm" className="text-sm">
              Use AI judge (slower)
            </Label>
          </div>
          <Gated reason={perms.write ? null : READ_ONLY_REASON}>
            <Button size="lg" onClick={runCheck} disabled={running}>
              {running ? <Loader2 className="animate-spin" aria-hidden /> : <Play aria-hidden />}
              {running ? "Checking..." : "Run governance check"}
            </Button>
          </Gated>
        </div>
      }
    />
  );

  const progress = running && (
    <div role="status" className="mb-6 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">
      <div className="flex items-center gap-2 font-medium">
        <Loader2 className="size-4 animate-spin" aria-hidden /> Checking your inventory against policy
      </div>
      <p className="mt-1 text-indigo-800">
        {useLlm ? "The AI judge is reading each system. This can take a minute or two." : "Running rule checks. This should only take a few seconds."}
      </p>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-indigo-100">
        <div className="h-full w-1/3 animate-[slide_1.4s_ease-in-out_infinite] rounded-full bg-indigo-500" />
      </div>
    </div>
  );

  if (error) return <>{header}<ErrorState error={error} onRetry={refetch} /></>;
  if (loading || !data) {
    return (
      <>
        {header}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-36" />
          ))}
        </div>
      </>
    );
  }

  const sys = data.systems ?? {};
  const risk = sys.by_risk ?? {};
  const rev = data.reviews ?? { by_status: {}, open_by_severity: {}, open: 0 };
  const sev = rev.open_by_severity ?? {};
  const escalated = rev.by_status?.escalated ?? rev.escalated ?? 0;
  const pending = rev.by_status?.pending ?? 0;
  const chain = data.audit_chain;
  const docs = data.documents ?? {};
  const cov = sys.coverage ?? {};
  const covMax = Math.max(1, sys.total ?? 0, ...Object.values(cov));

  return (
    <>
      {header}
      {progress}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Kpi title="AI systems" value={num(sys.total ?? 0)}>
          <Segments
            label="Systems by risk tier"
            parts={[
              { key: "high", value: risk.high ?? 0, color: "bg-red-500", name: "High" },
              { key: "medium", value: risk.medium ?? 0, color: "bg-amber-400", name: "Medium" },
              { key: "low", value: risk.low ?? 0, color: "bg-slate-400", name: "Low" },
              { key: "unknown", value: risk.unknown ?? 0, color: "bg-slate-200", name: "Unknown" },
            ]}
          />
        </Kpi>

        <Kpi title="Open reviews" value={num(rev.open ?? 0)} sub={`${escalated} escalated, ${pending} pending`}>
          <Segments
            label="Open reviews by severity"
            parts={[
              { key: "high", value: sev.high ?? 0, color: "bg-red-500", name: "High" },
              { key: "medium", value: sev.medium ?? 0, color: "bg-amber-400", name: "Medium" },
              { key: "low", value: sev.low ?? 0, color: "bg-slate-400", name: "Low" },
            ]}
          />
          <Link href="/review" className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
            Go to review <ArrowRight className="size-3.5" aria-hidden />
          </Link>
        </Kpi>

        <Kpi
          title="Shadow AI"
          value={num(sys.shadow_ai ?? 0)}
          sub="Systems found in documents or code but missing from the AI register."
        >
          <Link href="/inventory?filter=shadow" className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
            <EyeOff className="size-3.5" aria-hidden /> View in inventory
          </Link>
        </Kpi>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Audit chain</CardTitle>
          </CardHeader>
          <CardContent>
            {chain?.ok ? (
              <div className="flex items-center gap-2 text-emerald-700">
                <CheckCircle2 className="size-7" aria-hidden />
                <div>
                  <div className="text-lg font-semibold">Verified</div>
                  <div className="text-xs text-emerald-800/80">{num(chain.checked)} entries, none altered</div>
                </div>
              </div>
            ) : (
              <div role="alert" className="flex items-center gap-2 text-red-700">
                <AlertTriangle className="size-7" aria-hidden />
                <div>
                  <div className="text-lg font-semibold">Chain broken</div>
                  <div className="text-xs">First bad entry: #{chain?.first_bad_id ?? "unknown"}</div>
                </div>
              </div>
            )}
            <Link href="/audit" className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
              View audit log <ArrowRight className="size-3.5" aria-hidden />
            </Link>
          </CardContent>
        </Card>

        <Kpi
          title="Privacy protection"
          value={num(docs.redactions ?? 0)}
          sub={`sensitive values redacted across ${num(docs.extracted ?? 0)} processed documents (${num(docs.total ?? 0)} uploaded)`}
        >
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <ShieldCheck className="size-3.5" aria-hidden /> Redacted before any AI processing.
          </p>
        </Kpi>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-muted-foreground">Last evaluation</CardTitle>
          </CardHeader>
          <CardContent>
            {data.eval ? (
              <div className="space-y-3">
                <dl className="grid grid-cols-3 gap-2 text-center">
                  {[
                    ["Precision", data.eval.precision],
                    ["Recall", data.eval.recall],
                    ["F1", data.eval.f1],
                  ].map(([k, v]) => (
                    <div key={k as string}>
                      <dt className="text-xs text-muted-foreground">{k}</dt>
                      <dd className="text-xl font-semibold tabular-nums">{pct(v as number)}</dd>
                    </div>
                  ))}
                </dl>
                <Link href="/evals" className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
                  See details <ArrowRight className="size-3.5" aria-hidden />
                </Link>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                No evaluation has been run yet. See <Link href="/evals" className="text-primary underline">Evals</Link> for how to run one.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Source coverage</CardTitle>
            <p className="text-sm text-muted-foreground">How many systems each source has told us about.</p>
          </CardHeader>
          <CardContent className="space-y-3">
            {SOURCE_ORDER.map((s) => (
              <div key={s}>
                <div className="mb-1 flex justify-between text-sm">
                  <span>{SOURCE_LABELS[s]}</span>
                  <span className="tabular-nums text-muted-foreground">{cov[s] ?? 0}</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                  <div className="h-full rounded-full bg-indigo-500" style={{ width: `${((cov[s] ?? 0) / covMax) * 100}%` }} />
                </div>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle>Recent activity</CardTitle>
          </CardHeader>
          <CardContent>
            {(data.recent_activity ?? []).length === 0 ? (
              <EmptyState title="No activity yet" description="Actions like uploads, checks and decisions will show up here." />
            ) : (
              <ul className="divide-y">
                {(data.recent_activity ?? []).slice(0, 8).map((a, i) => (
                  <li key={a.id ?? i} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                    <div className="min-w-0">
                      <span className="font-medium">{humanAction(a.action)}</span>
                      {a.reason && <span className="ml-2 truncate text-muted-foreground">{a.reason}</span>}
                    </div>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      <TimeAgo iso={a.created_at} />
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <Dialog open={result !== null} onOpenChange={(o) => !o && setResult(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Governance check complete</DialogTitle>
            <DialogDescription>Here is what changed since the last check.</DialogDescription>
          </DialogHeader>
          {result && <CheckResultBody s={result} />}
          <DialogFooter>
            <Button variant="outline" onClick={() => setResult(null)}>
              Close
            </Button>
            <Link href="/review" className="inline-flex h-8 items-center justify-center rounded-lg bg-primary px-2.5 text-sm font-medium text-primary-foreground hover:bg-primary/90">
              Go to review
            </Link>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
