"use client";

import { ExternalLink, Lock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, LoadingRows, PageHeader, TimeAgo } from "@/components/app/common";
import { useApi } from "@/hooks/use-api";
import { num } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { ObsSummary } from "@/lib/types";

function Chip({ label, on }: { label: string; on?: boolean | string }) {
  const connected = on === true || on === "connected" || on === "enabled" || on === "on";
  return (
    <Badge variant="outline" className={connected ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "text-slate-500"}>
      <span className={cn("size-1.5 rounded-full", connected ? "bg-emerald-500" : "bg-slate-400")} aria-hidden />
      {label}: {connected ? "connected" : "not connected"}
    </Badge>
  );
}

function ExtLink({ href, children }: { href?: string | null; children: React.ReactNode }) {
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={cn(buttonVariants({ variant: "outline", size: "sm" }))}>
      {children} <ExternalLink aria-hidden /> <span className="sr-only">(opens in a new tab)</span>
    </a>
  );
}

export default function ObservabilityPage() {
  const { data, error, loading, refetch } = useApi<ObsSummary>("/observability/summary", { refreshMs: 30000 });
  if (error) return <><PageHeader title="Observability" /><ErrorState error={error} onRetry={refetch} /></>;
  if (loading || !data) return <><PageHeader title="Observability" /><LoadingRows rows={4} /></>;

  const m = data.metrics;
  const tiles: [string, number | null | undefined, string?][] = [
    ["AI calls", m.llm_calls],
    ["Tokens used", m.tokens],
    ["JSON repairs", m.json_repairs],
    ["Redactions", m.redactions],
    ["Documents processed", m.docs_processed],
    ["Avg AI latency", m.avg_llm_latency_s, "s"],
  ];
  const tools = [
    { name: "Grafana", href: data.links.grafana, on: data.status.opentelemetry, what: "Traces and timings for every request, via OpenTelemetry. Use it to see where time is spent." },
    { name: "Langfuse", href: data.links.langfuse, on: data.status.langfuse, what: "Follows each AI call: how long it took, how many tokens it used, and whether it succeeded." },
    { name: "LangSmith", href: data.links.langsmith, on: data.status.langsmith, what: `Records the steps of each governance check run${data.links.langsmith_project ? ` (project ${data.links.langsmith_project})` : ""}.` },
  ];

  return (
    <>
      <PageHeader title="Observability" description="See what the platform is doing behind the scenes, without exposing your documents." />

      <div className="mb-6 flex flex-wrap gap-2">
        <Chip label="OpenTelemetry" on={data.status.opentelemetry} />
        <Chip label="Langfuse" on={data.status.langfuse} />
        <Chip label="LangSmith" on={data.status.langsmith} />
      </div>

      <div className="mb-6 grid gap-4 md:grid-cols-3">
        {tools.map((t) => (
          <Card key={t.name}>
            <CardHeader>
              <CardTitle>{t.name}</CardTitle>
              <CardDescription>{t.what}</CardDescription>
            </CardHeader>
            <CardContent>
              {t.href ? <ExtLink href={t.href}>Open {t.name}</ExtLink> : <span className="text-sm text-muted-foreground">Not configured</span>}
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-3">
        {tiles.map(([label, v, unit]) => (
          <Card key={label}>
            <CardContent className="pt-4">
              <div className="text-sm text-muted-foreground">{label}</div>
              <div className={cn("mt-1 text-2xl font-semibold tabular-nums", v == null && "text-slate-400")}>{v == null ? "n/a" : `${num(v)}${unit ?? ""}`}</div>
            </CardContent>
          </Card>
        ))}
      </div>

      <p className="mb-8 flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
        <Lock className="mt-0.5 size-4 shrink-0" aria-hidden />
        {data.status.trace_content === false
          ? "Prompt and document text are NOT sent to tracing tools; only names, timings and token counts."
          : "Content tracing is enabled: prompt text may be sent to tracing tools. Disable it if your documents are sensitive."}
      </p>

      <h2 className="mb-3 text-lg font-semibold">Recent traces</h2>
      {data.recent_traces.length === 0 ? (
        <EmptyState title="No traces yet" description="Upload a document or run a governance check to create one." />
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow><TableHead>Type</TableHead><TableHead>Trace</TableHead><TableHead>When</TableHead><TableHead className="text-right">Items</TableHead><TableHead className="text-right">Open</TableHead></TableRow>
            </TableHeader>
            <TableBody>
              {data.recent_traces.map((t) => (
                <TableRow key={t.trace_id}>
                  <TableCell className="font-medium">{t.kind === "check" ? "Governance check" : "Document"}</TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground" title={t.trace_id}>{t.trace_id.slice(0, 12)}</TableCell>
                  <TableCell className="text-muted-foreground"><TimeAgo iso={t.at} /></TableCell>
                  <TableCell className="text-right tabular-nums">{t.count ?? "-"}</TableCell>
                  <TableCell className="text-right">
                    <span className="inline-flex gap-2">
                      <ExtLink href={t.grafana_url}>Grafana</ExtLink>
                      <ExtLink href={t.langfuse_url}>Langfuse</ExtLink>
                    </span>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}
