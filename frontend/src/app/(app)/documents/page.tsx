"use client";

import * as React from "react";
import { FileText, FileUp, Loader2, ShieldCheck, UploadCloud } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, Gated, LoadingRows, PageHeader, Stat, TimeAgo } from "@/components/app/common";
import { ConfidenceMeter, MethodBadge, RiskBadge, StatusBadge, VerifiedIcon } from "@/components/app/badges";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { can, READ_ONLY_REASON } from "@/lib/permissions";
import { formatBytes, num } from "@/lib/format";
import { notifyError } from "@/lib/notify";
import { cn } from "@/lib/utils";
import type { DocumentDetail, DocumentRow } from "@/lib/types";

const ALLOWED = [".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md"];
const MAX_BYTES = 10 * 1024 * 1024;

function UploadZone({ disabledReason, onUploaded }: { disabledReason: string | null; onUploaded: () => void }) {
  const [drag, setDrag] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const input = React.useRef<HTMLInputElement>(null);

  async function upload(files: FileList | File[]) {
    for (const f of Array.from(files)) {
      const ext = "." + (f.name.split(".").pop() ?? "").toLowerCase();
      if (!ALLOWED.includes(ext)) {
        toast.error(`${f.name} was not uploaded`, { description: `Supported types: ${ALLOWED.join(", ")}` });
        continue;
      }
      if (f.size > MAX_BYTES) {
        toast.error(`${f.name} was not uploaded`, { description: "Files can be at most 10 MB." });
        continue;
      }
      setBusy(true);
      try {
        const form = new FormData();
        form.append("file", f);
        await api("/documents", { method: "POST", form });
        toast.success(`${f.name} uploaded`, { description: "We are reading it now." });
        onUploaded();
      } catch (e) {
        notifyError(e, `${f.name} was not uploaded`);
      } finally {
        setBusy(false);
      }
    }
  }

  const disabled = !!disabledReason || busy;
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabledReason) setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        if (!disabledReason) void upload(e.dataTransfer.files);
      }}
      className={cn(
        "flex flex-col items-center rounded-xl border-2 border-dashed bg-card px-6 py-8 text-center transition-colors",
        drag ? "border-primary bg-accent" : "border-slate-300",
        disabledReason && "opacity-70",
      )}
    >
      <UploadCloud className="mb-2 size-8 text-primary" aria-hidden />
      <p className="font-medium">Drag a file here to upload</p>
      <p className="mt-1 text-sm text-muted-foreground">Policies, AI registers or any document describing AI systems. PDF, Word, Excel, CSV, text or Markdown, up to 10 MB.</p>
      <input
        ref={input}
        type="file"
        multiple
        className="sr-only"
        aria-label="Choose files to upload"
        accept={ALLOWED.join(",")}
        onChange={(e) => {
          if (e.target.files) void upload(e.target.files);
          e.target.value = "";
        }}
      />
      <div className="mt-4">
        <Gated reason={disabledReason}>
          <Button onClick={() => input.current?.click()} disabled={disabled}>
            {busy ? <Loader2 className="animate-spin" aria-hidden /> : <FileUp aria-hidden />}
            {busy ? "Uploading..." : "Choose files"}
          </Button>
        </Gated>
      </div>
    </div>
  );
}

function PrivacyNote({ total }: { total: number }) {
  return (
    <p className="flex gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-sm text-emerald-900">
      <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>
        {total} sensitive value{total === 1 ? "" : "s"} (emails, phone numbers, IDs) {total === 1 ? "was" : "were"} redacted before AI processing; originals never leave your environment.
      </span>
    </p>
  );
}

function DocDetail({ id }: { id: string | number }) {
  const { data, error, loading, refetch } = useApi<DocumentDetail>(`/documents/${id}`, {
    refreshMs: (d) => (d && (d.status === "uploaded" || d.status === "parsing") ? 3000 : false),
  });
  if (error) return <ErrorState error={error} onRetry={refetch} />;
  if (loading || !data) return <LoadingRows rows={4} />;
  const systems = data.extraction?.systems ?? [];
  const reqs = data.extraction?.requirements ?? [];
  const stats = data.extraction?.stats ?? {};
  const busy = data.status === "uploaded" || data.status === "parsing";

  return (
    <div className="space-y-6 px-4 pb-8">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={data.status} />
        {data.kind && data.kind !== "unknown" && <Badge variant="outline" className="capitalize">{data.kind}</Badge>}
        <span className="text-sm text-muted-foreground">{formatBytes(data.size_bytes ?? data.size)}</span>
      </div>

      {busy && (
        <div role="status" className="flex items-center gap-3 rounded-lg border border-indigo-200 bg-indigo-50 p-4 text-sm text-indigo-900">
          <Loader2 className="size-5 animate-spin" aria-hidden />
          <div>
            <p className="font-medium">Reading document...</p>
            <p className="text-indigo-800">Long policy PDFs can take about a minute. This panel updates on its own.</p>
          </div>
        </div>
      )}
      {data.status === "failed" && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p className="font-medium">This document could not be processed.</p>
          {data.error && <p className="mt-1">{data.error}</p>}
        </div>
      )}
      {data.status === "extracted" && <PrivacyNote total={data.redaction_stats?.total ?? 0} />}

      {data.status === "extracted" && (
        <>
          <section aria-labelledby="sys-h">
            <h3 id="sys-h" className="mb-2 font-medium">AI systems found ({systems.length})</h3>
            {systems.length === 0 ? (
              <p className="text-sm text-muted-foreground">No AI systems were described in this document.</p>
            ) : (
              <ul className="space-y-3">
                {systems.map((s, i) => (
                  <li key={i} className="rounded-lg border bg-card p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{s.name}</span>
                      <RiskBadge risk={s.risk_tier} />
                      <MethodBadge method={s.method} />
                    </div>
                    <dl className="mt-3 grid grid-cols-2 gap-3">
                      <Stat label="Owner">{s.owner ?? <span className="text-muted-foreground">Not stated</span>}</Stat>
                      <Stat label="Human oversight"><span className="capitalize">{s.human_oversight ?? "unknown"}</span></Stat>
                      <Stat label="Customer-facing">{s.customer_facing == null ? "Unknown" : s.customer_facing ? "Yes" : "No"}</Stat>
                      <Stat label="Confidence"><ConfidenceMeter value={s.confidence} /></Stat>
                    </dl>
                    {s.evidence?.quote && (
                      <blockquote className="mt-3 border-l-2 border-indigo-200 pl-3 text-sm text-slate-600">
                        <p>&ldquo;{s.evidence.quote}&rdquo;</p>
                        <div className="mt-1 flex items-center gap-2">
                          <VerifiedIcon verified={s.evidence.verified} />
                          {s.evidence.ref && <span className="text-xs text-muted-foreground">{s.evidence.ref}</span>}
                        </div>
                      </blockquote>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="req-h">
            <h3 id="req-h" className="mb-2 font-medium">Policy requirements ({reqs.length})</h3>
            {reqs.length === 0 ? (
              <p className="text-sm text-muted-foreground">No policy requirements were found.</p>
            ) : (
              <ul className="space-y-2">
                {reqs.map((r) => (
                  <li key={r.id} className="rounded-lg border bg-card p-3 text-sm">
                    <div className="mb-1 flex flex-wrap items-center gap-2">
                      <Badge variant="secondary">{r.id}</Badge>
                      {r.type && <Badge variant="outline">{r.type.replace(/_/g, " ")}</Badge>}
                      {r.applies_to && <span className="text-xs text-muted-foreground">Applies to: {Array.isArray(r.applies_to) ? r.applies_to.join(", ") : r.applies_to}</span>}
                    </div>
                    <p>{r.text}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="stat-h">
            <h3 id="stat-h" className="mb-2 font-medium">Processing details</h3>
            <dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-3">
              {Object.entries(stats).map(([k, v]) => (
                <div key={k} className="rounded-md bg-muted px-3 py-2">
                  <dt className="text-xs text-muted-foreground">{k.replace(/_/g, " ")}</dt>
                  <dd className="font-medium tabular-nums">{typeof v === "number" ? num(v) : String(v)}</dd>
                </div>
              ))}
            </dl>
          </section>
        </>
      )}
    </div>
  );
}

export default function DocumentsPage() {
  const { user } = useAuth();
  const perms = can(user?.role);
  const { data, error, loading, refetch } = useApi<DocumentRow[]>("/documents", {
    refreshMs: (d) => (d?.some((x) => x.status === "uploaded" || x.status === "parsing") ? 3000 : false),
  });
  const [selected, setSelected] = React.useState<DocumentRow | null>(null);

  return (
    <>
      <PageHeader title="Documents" description="Upload policies and AI registers. We extract the AI systems and rules they describe, with sensitive data removed first." />
      <UploadZone disabledReason={perms.write ? null : READ_ONLY_REASON} onUploaded={refetch} />

      <div className="mt-8">
        {error ? (
          <ErrorState error={error} onRetry={refetch} />
        ) : loading ? (
          <LoadingRows />
        ) : !data || data.length === 0 ? (
          <EmptyState icon={<FileText className="size-8" aria-hidden />} title="No documents yet" description="Upload your AI register or policy to get started." />
        ) : (
          <div className="rounded-xl border bg-card">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>File</TableHead>
                  <TableHead>Kind</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Size</TableHead>
                  <TableHead className="text-right">Redactions</TableHead>
                  <TableHead>Uploaded</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.map((d) => (
                  <TableRow
                    key={d.id}
                    tabIndex={0}
                    role="button"
                    aria-label={`Open details for ${d.filename}`}
                    className="cursor-pointer focus-visible:bg-muted focus-visible:outline-none"
                    onClick={() => setSelected(d)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelected(d);
                      }
                    }}
                  >
                    <TableCell className="max-w-64 truncate font-medium">{d.filename}</TableCell>
                    <TableCell className="capitalize">{d.kind && d.kind !== "unknown" ? d.kind : "-"}</TableCell>
                    <TableCell>
                      <span className="inline-flex items-center gap-1.5">
                        <StatusBadge status={d.status} />
                        {(d.status === "uploaded" || d.status === "parsing") && <Loader2 className="size-3.5 animate-spin text-muted-foreground" aria-label="In progress" />}
                      </span>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatBytes(d.size_bytes ?? d.size)}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.redaction_stats?.total ?? "-"}</TableCell>
                    <TableCell className="text-muted-foreground"><TimeAgo iso={d.created_at} /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </div>

      <Sheet open={selected !== null} onOpenChange={(o) => !o && setSelected(null)}>
        <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
          <SheetHeader>
            <SheetTitle className="break-all pr-8">{selected?.filename}</SheetTitle>
            <SheetDescription>What we read from this document.</SheetDescription>
          </SheetHeader>
          {selected && <DocDetail id={selected.id} />}
        </SheetContent>
      </Sheet>
    </>
  );
}
