"use client";

import * as React from "react";
import { CheckCircle2, Link2, Loader2, ScrollText, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, LoadingRows, PageHeader, TimeAgo } from "@/components/app/common";
import { useApi } from "@/hooks/use-api";
import { actionGroup, humanAction, num } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { AuditEntry, AuditVerify } from "@/lib/types";

const GROUPS = [
  { id: "all", label: "All" },
  { id: "auth", label: "Sign-in" },
  { id: "document", label: "Documents" },
  { id: "review", label: "Reviews" },
  { id: "check", label: "Checks" },
  { id: "connector", label: "Connectors" },
  { id: "sdk", label: "SDK and keys" },
];

export default function AuditPage() {
  const log = useApi<AuditEntry[]>("/audit", { query: { limit: 200 } });
  const verify = useApi<AuditVerify>("/audit/verify");
  const [group, setGroup] = React.useState("all");
  const [verifying, setVerifying] = React.useState(false);

  const rows = (log.data ?? []).filter((e) => group === "all" || actionGroup(e.action) === group);

  async function verifyNow() {
    setVerifying(true);
    await verify.refetch();
    setTimeout(() => setVerifying(false), 600);
  }

  if (log.error) {
    return (
      <>
        <PageHeader title="Audit log" />
        <ErrorState error={log.error} onRetry={log.refetch} />
      </>
    );
  }

  const v = verify.data;
  return (
    <>
      <PageHeader title="Audit log" description="A permanent record of who did what, and when." />

      <div
        className={cn(
          "mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border p-4",
          !v ? "bg-card" : v.ok ? "border-emerald-200 bg-emerald-50" : "border-red-200 bg-red-50",
        )}
        role="status"
        aria-live="polite"
      >
        <div className="flex items-start gap-3">
          {!v ? (
            <Loader2 className="mt-0.5 size-6 animate-spin text-muted-foreground" aria-hidden />
          ) : v.ok ? (
            <CheckCircle2 className="mt-0.5 size-6 text-emerald-600" aria-hidden />
          ) : (
            <ShieldAlert className="mt-0.5 size-6 text-red-600" aria-hidden />
          )}
          <div>
            <p className="font-medium">
              {!v ? "Checking the chain..." : v.ok ? `Chain verified: ${num(v.checked)} entries intact` : `Chain broken at entry #${v.first_bad_id ?? "unknown"}`}
            </p>
            <p className="mt-0.5 flex items-center gap-1.5 text-sm text-muted-foreground">
              <Link2 className="size-3.5" aria-hidden /> Each entry is hash-chained to the previous one; any edit to history breaks the chain.
            </p>
          </div>
        </div>
        <Button variant="outline" onClick={verifyNow} disabled={verifying}>
          {verifying && <Loader2 className="animate-spin" aria-hidden />} Verify now
        </Button>
      </div>

      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filter by action type">
        {GROUPS.map((g) => (
          <button
            key={g.id}
            type="button"
            aria-pressed={group === g.id}
            onClick={() => setGroup(g.id)}
            className={cn(
              "rounded-full border px-3 py-1 text-sm outline-none transition-colors focus-visible:ring-3 focus-visible:ring-ring/50",
              group === g.id ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:bg-muted",
            )}
          >
            {g.label}
          </button>
        ))}
      </div>

      {log.loading ? (
        <LoadingRows />
      ) : rows.length === 0 ? (
        <EmptyState icon={<ScrollText className="size-8" aria-hidden />} title="No entries" description="Nothing in this category yet." />
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Action</TableHead>
                <TableHead>Entity</TableHead>
                <TableHead>Reason</TableHead>
                <TableHead>When</TableHead>
                <TableHead>Hash</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((e) => (
                <TableRow key={e.id}>
                  <TableCell className="font-medium">{humanAction(e.action)}</TableCell>
                  <TableCell className="text-muted-foreground">
                    {e.entity_type ?? "-"}
                    {e.entity_id ? <span className="ml-1 font-mono text-xs">{String(e.entity_id).slice(0, 8)}</span> : null}
                  </TableCell>
                  <TableCell className="max-w-72 truncate" title={e.reason ?? undefined}>{e.reason ?? "-"}</TableCell>
                  <TableCell className="text-muted-foreground"><TimeAgo iso={e.created_at} /></TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground" title={e.hash}>{e.hash.slice(0, 10)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}
