"use client";

import * as React from "react";
import { CheckCircle2, ChevronDown, FlaskConical, Info } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, LoadingRows, PageHeader, TimeAgo } from "@/components/app/common";
import { useApi } from "@/hooks/use-api";
import { absoluteTime, num, pct, ruleTitle } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { EvalCase, EvalHistoryRow, EvalLatest } from "@/lib/types";

function Metric({ label, value, tone }: { label: string; value: string; tone?: "good" | "bad" }) {
  return (
    <Card className={cn(tone === "good" && "border-emerald-200 bg-emerald-50", tone === "bad" && "border-red-200 bg-red-50")}>
      <CardContent className="pt-4">
        <div className="text-sm text-muted-foreground">{label}</div>
        <div className={cn("mt-1 text-3xl font-semibold tabular-nums", tone === "good" && "text-emerald-700", tone === "bad" && "text-red-700")}>{value}</div>
      </CardContent>
    </Card>
  );
}

function Spark({ rows }: { rows: EvalHistoryRow[] }) {
  const pts = [...rows].reverse();
  if (pts.length < 2) return null;
  const w = 240, h = 48;
  const x = (i: number) => (i / (pts.length - 1)) * (w - 8) + 4;
  const y = (v: number) => h - 6 - v * (h - 12);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.f1).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-12 w-60" role="img" aria-label={`F1 across the last ${pts.length} runs`}>
      <path d={path} fill="none" stroke="currentColor" className="text-indigo-500" strokeWidth="2" strokeLinejoin="round" />
      {pts.map((p, i) => <circle key={i} cx={x(i)} cy={y(p.f1)} r="2.5" className="fill-indigo-500" />)}
    </svg>
  );
}

function CaseRow({ c }: { c: EvalCase }) {
  const [open, setOpen] = React.useState(false);
  const f = c.findings;
  const id = `case-${c.name.replace(/\W+/g, "-")}`;
  const clean = f.misses.length === 0 && f.false_positives.length === 0;
  return (
    <div className="rounded-lg border bg-card">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-3 rounded-lg p-4 text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
        <div>
          <div className="font-medium">{c.name}</div>
          {c.description && <div className="text-sm text-muted-foreground">{c.description}</div>}
        </div>
        <div className="flex shrink-0 items-center gap-3 text-sm">
          {clean ? <span className="flex items-center gap-1 text-emerald-700"><CheckCircle2 className="size-4" aria-hidden /> All matched</span> : <span className="text-amber-700">{f.misses.length} missed, {f.false_positives.length} false</span>}
          <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} aria-hidden />
        </div>
      </button>
      {open && (
        <div id={id} className="space-y-3 border-t p-4 text-sm">
          <p className="text-muted-foreground">{f.tp} correct, {f.fp} false positives, {f.fn} missed. Routing agreement {pct(c.routing_agreement)}.</p>
          {[["Missed findings", f.misses], ["False positives", f.false_positives]].map(([title, list]) => {
            const items = list as { rule: string; system: string }[];
            return (
              <div key={title as string}>
                <h4 className="mb-1 font-medium">{title as string}</h4>
                {items.length === 0 ? <p className="text-muted-foreground">None</p> : (
                  <ul className="list-disc pl-5">{items.map((m, i) => <li key={i}>{ruleTitle(m.rule)} - {m.system}</li>)}</ul>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function EvalsPage() {
  const latest = useApi<EvalLatest>("/evals/latest");
  const history = useApi<EvalHistoryRow[]>("/evals/history");

  if (latest.error) return <><PageHeader title="Evals" /><ErrorState error={latest.error} onRetry={latest.refetch} /></>;
  if (latest.loading || !latest.data) return <><PageHeader title="Evals" /><LoadingRows rows={4} /></>;
  const d = latest.data;
  if (d.available === false || !d.summary) {
    return (
      <>
        <PageHeader title="Evals" description="How accurate the checks are against a labelled test set." />
        <EmptyState icon={<FlaskConical className="size-8" aria-hidden />} title="No evaluation has been run yet" description={d.hint ?? "Run the evaluation suite to see results here."}>
          {d.hint && <code className="rounded bg-muted px-2 py-1 font-mono text-xs">{d.hint}</code>}
        </EmptyState>
      </>
    );
  }
  const s = d.summary;
  const leaks = s.redaction?.leaks ?? 0;

  return (
    <>
      <PageHeader
        title="Evals"
        description="How accurate the checks are against a labelled test set."
        actions={
          <Badge variant="outline" className={d.mode === "live" ? "border-indigo-200 bg-indigo-50 text-indigo-700" : "text-slate-600"}>
            {d.mode === "live" ? "Live model run" : "Oracle run"}
          </Badge>
        }
      />
      <p className="-mt-3 mb-6 text-sm text-muted-foreground">
        Last run <span title={absoluteTime(d.run_at)}><TimeAgo iso={d.run_at} /></span>{d.model ? ` - ${d.model}` : ""}
        {s.runtime?.seconds != null ? ` - ${s.runtime.seconds}s, ${s.runtime.llm_calls ?? 0} AI calls` : ""}
      </p>

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Metric label="Precision" value={pct(s.findings.precision)} />
        <Metric label="Recall" value={pct(s.findings.recall)} />
        <Metric label="F1 score" value={pct(s.findings.f1)} />
        <Metric label={`Redaction leaks (of ${s.redaction?.pii_checked ?? 0} checked)`} value={String(leaks)} tone={leaks === 0 ? "good" : "bad"} />
        <Metric label="Routing agreement" value={pct(s.routing?.agreement)} />
      </div>

      <div className="mb-8 flex gap-3 rounded-lg border bg-card p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-indigo-600" aria-hidden />
        <p className="text-muted-foreground">
          <strong className="text-foreground">Oracle</strong> runs are deterministic: scripted answers stand in for the AI model, so they prove the plumbing (rules, routing, redaction) works but say nothing about model quality.{" "}
          <strong className="text-foreground">Live</strong> runs call the real model and show how well it actually performs.
        </p>
      </div>

      {s.extraction && (
        <section className="mb-8" aria-labelledby="ex-h">
          <h2 id="ex-h" className="mb-3 text-lg font-semibold">Extraction accuracy</h2>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            {Object.entries(s.extraction).map(([k, v]) => (
              <div key={k} className="rounded-lg border bg-card p-3">
                <div className="text-xs text-muted-foreground">{k.replace(/_/g, " ")}</div>
                <div className="text-lg font-semibold tabular-nums">{pct(v)}</div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="mb-8" aria-labelledby="rule-h">
        <h2 id="rule-h" className="mb-3 text-lg font-semibold">By rule</h2>
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow><TableHead>Rule</TableHead><TableHead className="text-right">Correct</TableHead><TableHead className="text-right">False positives</TableHead><TableHead className="text-right">Missed</TableHead><TableHead className="text-right">Precision</TableHead><TableHead className="text-right">Recall</TableHead></TableRow>
            </TableHeader>
            <TableBody>
              {(d.by_rule ?? []).map((r) => (
                <TableRow key={r.rule}>
                  <TableCell className="font-medium">{ruleTitle(r.rule)}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.tp}</TableCell>
                  <TableCell className={cn("text-right tabular-nums", r.fp > 0 && "text-red-700")}>{r.fp}</TableCell>
                  <TableCell className={cn("text-right tabular-nums", r.fn > 0 && "text-red-700")}>{r.fn}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(r.precision)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(r.recall)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </section>

      <section className="mb-8" aria-labelledby="case-h">
        <h2 id="case-h" className="mb-3 text-lg font-semibold">Test cases</h2>
        <div className="space-y-2">{(d.cases ?? []).map((c) => <CaseRow key={c.name} c={c} />)}</div>
      </section>

      <section aria-labelledby="hist-h">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 id="hist-h" className="text-lg font-semibold">History</h2>
          {history.data && <Spark rows={history.data} />}
        </div>
        {history.error ? <ErrorState error={history.error} onRetry={history.refetch} /> : history.loading ? <LoadingRows rows={2} /> : (history.data ?? []).length === 0 ? (
          <EmptyState title="No past runs" />
        ) : (
          <div className="overflow-x-auto rounded-xl border bg-card">
            <Table>
              <TableHeader>
                <TableRow><TableHead>Run</TableHead><TableHead>Mode</TableHead><TableHead className="text-right">Precision</TableHead><TableHead className="text-right">Recall</TableHead><TableHead className="text-right">F1</TableHead><TableHead className="text-right">TP / FP / FN</TableHead></TableRow>
              </TableHeader>
              <TableBody>
                {history.data!.map((h) => (
                  <TableRow key={h.file}>
                    <TableCell><TimeAgo iso={h.run_at} /></TableCell>
                    <TableCell className="capitalize">{h.mode}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct(h.precision)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct(h.recall)}</TableCell>
                    <TableCell className="text-right tabular-nums">{pct(h.f1)}</TableCell>
                    <TableCell className="text-right tabular-nums">{num(h.tp)} / {num(h.fp)} / {num(h.fn)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </section>
    </>
  );
}
