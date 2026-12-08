"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Boxes, EyeOff, Search, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, LoadingRows, PageHeader, TimeAgo } from "@/components/app/common";
import { ConfidenceMeter, ConflictBadge, MethodBadge, RiskBadge, SeverityBadge, SourceChip, StatusBadge, UnknownValue } from "@/components/app/badges";
import { useApi } from "@/hooks/use-api";
import { ruleTitle, SOURCE_LABELS, SOURCE_ORDER, sourceLabel } from "@/lib/format";
import { COMPARE_FIELDS, conflictingFields, fieldValue, isShadow, primary, sourcesOf } from "@/lib/inventory";
import type { SystemDetail, SystemRow } from "@/lib/types";
import { cn } from "@/lib/utils";

const RISK_ITEMS = [
  { value: "all", label: "All risk levels" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
  { value: "unknown", label: "Unknown" },
];
const SOURCE_ITEMS = [{ value: "all", label: "All sources" }, ...SOURCE_ORDER.map((s) => ({ value: s, label: SOURCE_LABELS[s] }))];

function Cell({ v }: { v: string | null }) {
  return v == null ? <UnknownValue>Not stated</UnknownValue> : <span className="capitalize">{v}</span>;
}

function SystemSheetBody({ id }: { id: string | number }) {
  const { data, error, loading, refetch } = useApi<SystemDetail>(`/systems/${id}`);
  if (error) return <ErrorState error={error} onRetry={refetch} />;
  if (loading || !data) return <div className="px-4"><LoadingRows rows={4} /></div>;
  const { versions, findings } = data;
  // The detail endpoint returns versions only; rebuild "latest per source" for the comparison.
  const system: SystemRow = {
    id: data.system.id,
    key: data.system.external_key ?? "",
    current_version: data.system.current_version,
    sources: {},
  };
  for (const v of [...versions].sort((a, b) => a.version - b.version)) {
    system.sources[v.source] = { version: v.version, data: v.data, confidence: v.confidence, created_at: v.created_at };
  }
  const sources = sourcesOf(system);
  const conflicts = new Set(conflictingFields(system));
  const timeline = [...versions].sort((a, b) => (a.created_at < b.created_at ? 1 : -1));

  return (
    <div className="space-y-6 px-4 pb-8">
      <section aria-labelledby="cmp-h">
        <h3 id="cmp-h" className="mb-2 font-medium">What each source says</h3>
        {conflicts.size > 0 && (
          <p className="mb-2 flex items-center gap-2 text-sm text-amber-800">
            <TriangleAlert className="size-4" aria-hidden /> Sources disagree on: {[...conflicts].join(", ")}.
          </p>
        )}
        <div className="overflow-x-auto rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Field</TableHead>
                {sources.map((s) => (
                  <TableHead key={s}><SourceChip source={s} /></TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {COMPARE_FIELDS.map((f) => {
                const disagree = conflicts.has(f.label);
                return (
                  <TableRow key={f.key}>
                    <TableCell className="font-medium">{f.label}</TableCell>
                    {sources.map((s) => (
                      <TableCell key={s} className={cn(disagree && "bg-amber-50 font-medium text-amber-900")}>
                        <Cell v={fieldValue(system.sources[s]!.data, f.key)} />
                      </TableCell>
                    ))}
                  </TableRow>
                );
              })}
              <TableRow>
                <TableCell className="font-medium">Confidence</TableCell>
                {sources.map((s) => (
                  <TableCell key={s}><ConfidenceMeter value={system.sources[s]!.confidence} /></TableCell>
                ))}
              </TableRow>
              <TableRow>
                <TableCell className="font-medium">Found by</TableCell>
                {sources.map((s) => (
                  <TableCell key={s}><MethodBadge method={system.sources[s]!.data.method} /></TableCell>
                ))}
              </TableRow>
            </TableBody>
          </Table>
        </div>
        <ul className="mt-3 space-y-2">
          {sources.map((s) => {
            const ev = system.sources[s]!.data.evidence;
            return ev?.quote ? (
              <li key={s} className="text-sm text-slate-600">
                <SourceChip source={s} /> <span className="ml-1">&ldquo;{ev.quote.length > 220 ? ev.quote.slice(0, 220) + "..." : ev.quote}&rdquo;</span>
              </li>
            ) : null;
          })}
        </ul>
      </section>

      <section aria-labelledby="find-h">
        <h3 id="find-h" className="mb-2 font-medium">Open findings ({findings.length})</h3>
        {findings.length === 0 ? (
          <p className="text-sm text-muted-foreground">No findings for this system.</p>
        ) : (
          <ul className="space-y-2">
            {findings.map((f) => (
              <li key={String(f.review_id)}>
                <Link href={`/review?focus=${f.review_id}`} className="block rounded-lg border bg-card p-3 text-sm outline-none transition-colors hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <span className="font-medium">{ruleTitle(f.rule_id)}</span>
                    <SeverityBadge severity={f.severity} />
                    <StatusBadge status={f.status} />
                  </div>
                  <p className="text-muted-foreground">{f.message}</p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="hist-h">
        <h3 id="hist-h" className="mb-3 font-medium">Version history</h3>
        <ol className="relative space-y-4 border-l pl-5">
          {timeline.map((v, i) => (
            <li key={`${v.source}-${v.version}-${i}`} className="relative">
              <span className="absolute -left-[26px] top-1.5 size-2.5 rounded-full border-2 border-background bg-indigo-500" aria-hidden />
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium">Version {v.version}</span>
                <SourceChip source={v.source} />
                <span className="text-xs text-muted-foreground"><TimeAgo iso={v.created_at} /></span>
              </div>
              {v.source_ref && <p className="mt-0.5 text-xs text-muted-foreground">{v.source_ref}</p>}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

function InventoryInner() {
  const params = useSearchParams();
  const { data, error, loading, refetch } = useApi<SystemRow[]>("/systems");
  const [q, setQ] = React.useState("");
  const [risk, setRisk] = React.useState("all");
  const [source, setSource] = React.useState("all");
  const [shadowOnly, setShadowOnly] = React.useState(params.get("filter") === "shadow");
  const [selected, setSelected] = React.useState<SystemRow | null>(null);

  const anyRegister = !!data?.some((s) => s.sources.register);
  const rows = React.useMemo(() => {
    return (data ?? [])
      .map((s) => ({ s, p: primary(s) }))
      .filter(({ s, p }) => {
        if (q && !`${p.name} ${p.owner ?? ""} ${p.vendor ?? ""}`.toLowerCase().includes(q.toLowerCase())) return false;
        if (risk !== "all" && (p.risk_tier ?? "unknown") !== risk) return false;
        if (source !== "all" && !s.sources[source as keyof SystemRow["sources"]]) return false;
        if (shadowOnly && !isShadow(s, anyRegister)) return false;
        return true;
      })
      .sort((a, b) => a.p.name.localeCompare(b.p.name));
  }, [data, q, risk, source, shadowOnly, anyRegister]);

  return (
    <>
      <PageHeader title="Inventory" description="Every AI system we know about, combined from your register, policy documents, code scans and the monitoring SDK." />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="relative min-w-56 flex-1">
          <Label htmlFor="inv-search" className="sr-only">Search systems</Label>
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" aria-hidden />
          <Input id="inv-search" placeholder="Search by name, owner or vendor" className="h-9 pl-8" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div>
          <Label htmlFor="risk-filter" className="sr-only">Risk filter</Label>
          <Select items={RISK_ITEMS} value={risk} onValueChange={(v) => setRisk(v ?? "all")}>
            <SelectTrigger id="risk-filter" className="h-9 w-40" aria-label="Filter by risk"><SelectValue /></SelectTrigger>
            <SelectContent>{RISK_ITEMS.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}</SelectContent>
          </Select>
        </div>
        <div>
          <Label htmlFor="src-filter" className="sr-only">Source filter</Label>
          <Select items={SOURCE_ITEMS} value={source} onValueChange={(v) => setSource(v ?? "all")}>
            <SelectTrigger id="src-filter" className="h-9 w-40" aria-label="Filter by source"><SelectValue /></SelectTrigger>
            <SelectContent>{SOURCE_ITEMS.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}</SelectContent>
          </Select>
        </div>
        <div className="flex h-9 items-center gap-2">
          <Switch id="shadow" checked={shadowOnly} onCheckedChange={setShadowOnly} />
          <Label htmlFor="shadow" className="text-sm">Missing from register</Label>
        </div>
      </div>

      {error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : loading ? (
        <LoadingRows />
      ) : (data ?? []).length === 0 ? (
        <EmptyState icon={<Boxes className="size-8" aria-hidden />} title="No AI systems yet" description="Upload an AI register or policy on the Documents page, or scan a repository on Connectors." />
      ) : rows.length === 0 ? (
        <EmptyState title="Nothing matches these filters" description="Try clearing the search or filters." />
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>System</TableHead>
                <TableHead>Risk</TableHead>
                <TableHead>Owner</TableHead>
                <TableHead>Oversight</TableHead>
                <TableHead>Customer-facing</TableHead>
                <TableHead>Vendor</TableHead>
                <TableHead>Sources</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map(({ s, p }) => {
                const conflicts = conflictingFields(s);
                const shadow = isShadow(s, anyRegister);
                return (
                  <TableRow
                    key={s.id}
                    tabIndex={0}
                    role="button"
                    aria-label={`Open details for ${p.name}`}
                    className="cursor-pointer focus-visible:bg-muted focus-visible:outline-none"
                    onClick={() => setSelected(s)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelected(s);
                      }
                    }}
                  >
                    <TableCell className="font-medium">
                      <div>{p.name}</div>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {shadow && (
                          <Badge variant="outline" className="border-red-200 bg-red-50 text-red-700"><EyeOff className="size-3" aria-hidden /> Shadow AI</Badge>
                        )}
                        {conflicts.length > 0 && (
                          <span title={`Sources disagree on: ${conflicts.join(", ")}`}><ConflictBadge /></span>
                        )}
                      </div>
                    </TableCell>
                    <TableCell><RiskBadge risk={p.risk_tier} /></TableCell>
                    <TableCell><Cell v={fieldValue(p, "owner")} /></TableCell>
                    <TableCell><Cell v={fieldValue(p, "human_oversight")} /></TableCell>
                    <TableCell><Cell v={fieldValue(p, "customer_facing")} /></TableCell>
                    <TableCell><Cell v={fieldValue(p, "vendor")} /></TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">{sourcesOf(s).map((k) => <SourceChip key={k} source={k} />)}</div>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}

      <Sheet open={selected !== null} onOpenChange={(o) => !o && setSelected(null)}>
        <SheetContent className="w-full overflow-y-auto sm:max-w-3xl">
          <SheetHeader>
            <SheetTitle className="pr-8">{selected ? primary(selected).name : ""}</SheetTitle>
            <SheetDescription>
              {selected ? `Seen in ${sourcesOf(selected).map(sourceLabel).join(", ")}.` : ""}
            </SheetDescription>
          </SheetHeader>
          {selected && <SystemSheetBody id={selected.id} />}
        </SheetContent>
      </Sheet>
    </>
  );
}

export default function InventoryPage() {
  return (
    <React.Suspense fallback={<LoadingRows />}>
      <InventoryInner />
    </React.Suspense>
  );
}
