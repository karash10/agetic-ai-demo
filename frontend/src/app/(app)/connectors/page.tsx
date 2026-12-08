"use client";

import * as React from "react";
import { Check, Copy, Gauge, GitBranch, KeyRound, Loader2, ScanSearch, ShieldAlert, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EmptyState, ErrorState, Gated, LoadingRows, PageHeader, TimeAgo } from "@/components/app/common";
import { useApi } from "@/hooks/use-api";
import { API_URL, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { can, READ_ONLY_REASON } from "@/lib/permissions";
import { notifyError } from "@/lib/notify";
import type { ApiKey, Connector, ScanResult } from "@/lib/types";

const TYPE_ITEMS = [
  { value: "local", label: "Local sample repo" },
  { value: "github", label: "GitHub repository" },
];
const REPO_RE = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;

function optionList(c?: Connector): { value: string; label: string }[] {
  return (c?.options ?? []).map((o) =>
    typeof o === "string" ? { value: o, label: o } : { value: String(o.value ?? o.id ?? o.name), label: String(o.label ?? o.name ?? o.value ?? o.id) },
  );
}

function modelList(m?: string | string[] | null): string[] {
  if (!m) return [];
  return Array.isArray(m) ? m : m.split(",").map((x) => x.trim()).filter(Boolean);
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [done, setDone] = React.useState(false);
  return (
    <Button
      variant="outline"
      size="sm"
      aria-label={label}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {
          toast.error("Could not copy. Select the text and copy it manually.");
        }
      }}
    >
      {done ? <Check aria-hidden /> : <Copy aria-hidden />} {done ? "Copied" : "Copy"}
    </Button>
  );
}

function ScanCard({ connectors, canWrite }: { connectors: Connector[]; canWrite: boolean }) {
  const local = connectors.find((c) => c.id === "local");
  const github = connectors.find((c) => c.id === "github");
  const opts = optionList(local);
  const [type, setType] = React.useState<"local" | "github">("local");
  const [localTarget, setLocalTarget] = React.useState<string>(opts[0]?.value ?? "");
  const [repo, setRepo] = React.useState("");
  const [ref, setRef] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [result, setResult] = React.useState<ScanResult | null>(null);

  const repoInvalid = type === "github" && repo.length > 0 && !REPO_RE.test(repo.trim());
  const target = type === "local" ? localTarget : repo.trim();
  const ready = type === "local" ? !!localTarget : REPO_RE.test(repo.trim());

  async function scan() {
    setBusy(true);
    setResult(null);
    try {
      const r = await api<ScanResult>("/connectors/scan", {
        method: "POST",
        body: { type, target, ...(type === "github" && ref.trim() ? { ref: ref.trim() } : {}) },
      });
      setResult(r);
      toast.success("Scan complete", { description: r.stats.ai_usage_found ? "AI usage found" : "No AI usage found" });
    } catch (e) {
      notifyError(e, "Scan failed");
    } finally {
      setBusy(false);
    }
  }

  const st = result?.stats;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><ScanSearch className="size-4" aria-hidden /> Scan a code repository</CardTitle>
        <CardDescription>Read-only. We look for AI libraries, model names and hardcoded credentials, and add what we find to your inventory.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-[12rem_1fr]">
          <div className="space-y-1.5">
            <Label htmlFor="scan-type">Source</Label>
            <Select items={TYPE_ITEMS} value={type} onValueChange={(v) => setType((v as "local" | "github") ?? "local")}>
              <SelectTrigger id="scan-type" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{TYPE_ITEMS.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          {type === "local" ? (
            <div className="space-y-1.5">
              <Label htmlFor="scan-local">Sample repository</Label>
              <Select items={opts} value={localTarget} onValueChange={(v) => setLocalTarget(v ?? "")}>
                <SelectTrigger id="scan-local" className="w-full"><SelectValue placeholder="Choose a sample" /></SelectTrigger>
                <SelectContent>{opts.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}</SelectContent>
              </Select>
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-[1fr_9rem]">
              <div className="space-y-1.5">
                <Label htmlFor="scan-repo">Repository (owner/repo)</Label>
                <Input id="scan-repo" placeholder={github?.target_hint ?? "owner/repo"} value={repo} onChange={(e) => setRepo(e.target.value)} aria-invalid={repoInvalid} aria-describedby="repo-help" />
                <p id="repo-help" className={repoInvalid ? "text-xs text-red-600" : "text-xs text-muted-foreground"}>
                  {repoInvalid ? "Use the form owner/repo, for example acme/credit-scoring." : github?.token_configured === false ? "No GitHub token is configured on the server, so only public repositories can be read." : "Public or accessible repositories only."}
                </p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="scan-ref">Branch (optional)</Label>
                <Input id="scan-ref" placeholder="main" value={ref} onChange={(e) => setRef(e.target.value)} />
              </div>
            </div>
          )}
        </div>
        <Gated reason={canWrite ? null : READ_ONLY_REASON}>
          <Button onClick={scan} disabled={busy || !ready}>
            {busy ? <Loader2 className="animate-spin" aria-hidden /> : <GitBranch aria-hidden />} {busy ? "Scanning..." : "Scan repository"}
          </Button>
        </Gated>

        {busy && <p role="status" className="text-sm text-muted-foreground">Scanning files. This can take a little while for larger repositories.</p>}

        {result && st && (
          <div className="space-y-4 rounded-xl border bg-muted/40 p-4" aria-live="polite">
            <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-sm">
              <span><strong>{st.files_scanned ?? 0}</strong> files scanned</span>
              <span><strong>{st.ai_usage_found ? "AI usage found" : "No AI usage found"}</strong></span>
              <span className="text-muted-foreground">{result.saved.created ?? 0} added to inventory, {result.saved.new_versions ?? 0} updated, {result.saved.unchanged ?? 0} unchanged</span>
            </div>
            {(st.secrets_suspected ?? 0) > 0 ? (
              <p role="alert" className="flex gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
                <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span>{st.secrets_suspected} possible hardcoded credential{st.secrets_suspected === 1 ? "" : "s"} found. The values are never shown or stored. Rotate them and move them to a secret manager.</span>
              </p>
            ) : (
              <p className="flex items-center gap-2 text-sm text-emerald-700"><Check className="size-4" aria-hidden /> No hardcoded credentials suspected.</p>
            )}
            <div className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
              <div>
                <span className="text-muted-foreground">Providers: </span>
                {(st.providers ?? []).length ? (st.providers ?? []).map((p) => <Badge key={p} variant="secondary" className="mr-1">{p}</Badge>) : "none"}
              </div>
              <div>
                <span className="text-muted-foreground">Frameworks: </span>
                {(st.frameworks ?? []).length ? (st.frameworks ?? []).map((p) => <Badge key={p} variant="secondary" className="mr-1">{p}</Badge>) : "none"}
              </div>
            </div>
            {result.systems.length > 0 && (
              <ul className="divide-y rounded-lg border bg-card">
                {result.systems.map((s, i) => (
                  <li key={i} className="p-3 text-sm">
                    <div className="font-medium">{s.name}</div>
                    <div className="mt-0.5 text-muted-foreground">
                      {s.vendor ? `Vendor: ${s.vendor}` : "Vendor unknown"}
                      {modelList(s.models).length > 0 && ` - Models: ${modelList(s.models).join(", ")}`}
                    </div>
                    {s.flags && s.flags.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{s.flags.map((f) => <Badge key={f} variant="outline" className="border-amber-200 bg-amber-50 text-amber-800">{f.replace(/_/g, " ")}</Badge>)}</div>}
                  </li>
                ))}
              </ul>
            )}
            {(st.errors ?? []).length > 0 && (
              <details className="text-sm text-muted-foreground">
                <summary className="cursor-pointer">{st.errors!.length} file{st.errors!.length === 1 ? "" : "s"} could not be read</summary>
                <ul className="mt-1 list-disc pl-5">{st.errors!.slice(0, 10).map((e, i) => <li key={i}>{e}</li>)}</ul>
              </details>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

const SNIPPET = `from truvan_monitor import instrument, monitor_llm, report_system

# 1. Register this application once at startup
report_system(
    name="Support Chatbot",
    owner="Digital Channels",
    risk_tier="medium",
    human_oversight="partial",
)

# 2. Track every model call
@monitor_llm(system="Support Chatbot")
def answer(question: str) -> str:
    return client.chat.completions.create(...).choices[0].message.content

instrument()  # sends usage to the platform with your API key`;

function KeysPanel() {
  const keys = useApi<ApiKey[]>("/ingest/keys");
  const [name, setName] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [created, setCreated] = React.useState<{ name: string; key: string; note?: string } | null>(null);
  const [revoke, setRevoke] = React.useState<ApiKey | null>(null);

  async function create() {
    setCreating(true);
    try {
      const r = await api<{ id: string; name: string; key: string; note?: string }>("/ingest/keys", { method: "POST", body: { name: name.trim() } });
      setCreated(r);
      setName("");
      await keys.refetch();
    } catch (e) {
      notifyError(e, "Could not create key");
    } finally {
      setCreating(false);
    }
  }
  async function doRevoke() {
    if (!revoke) return;
    try {
      await api(`/ingest/keys/${revoke.id}`, { method: "DELETE" });
      toast.success("Key revoked");
      setRevoke(null);
      await keys.refetch();
    } catch (e) {
      notifyError(e, "Could not revoke key");
    }
  }

  return (
    <div className="space-y-4">
      <h3 className="flex items-center gap-2 font-medium"><KeyRound className="size-4" aria-hidden /> Ingest API keys</h3>
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); if (name.trim()) void create(); }}>
        <div className="space-y-1.5">
          <Label htmlFor="key-name">Key name</Label>
          <Input id="key-name" className="w-64" placeholder="e.g. support-chatbot-prod" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <Button type="submit" disabled={creating || !name.trim()}>{creating && <Loader2 className="animate-spin" aria-hidden />} Create key</Button>
      </form>
      {keys.error ? (
        <ErrorState error={keys.error} onRetry={keys.refetch} />
      ) : keys.loading ? (
        <LoadingRows rows={2} />
      ) : (keys.data ?? []).length === 0 ? (
        <EmptyState title="No API keys yet" description="Create a key so an application can report to this platform." />
      ) : (
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow><TableHead>Name</TableHead><TableHead>Key</TableHead><TableHead>Created</TableHead><TableHead>Last used</TableHead><TableHead className="text-right">Status</TableHead></TableRow>
            </TableHeader>
            <TableBody>
              {keys.data!.map((k) => (
                <TableRow key={k.id}>
                  <TableCell className="font-medium">{k.name}</TableCell>
                  <TableCell className="font-mono text-xs">{k.prefix}...</TableCell>
                  <TableCell><TimeAgo iso={k.created_at} /></TableCell>
                  <TableCell>{k.last_used_at ? <TimeAgo iso={k.last_used_at} /> : <span className="text-muted-foreground">Never</span>}</TableCell>
                  <TableCell className="text-right">
                    {k.revoked_at ? (
                      <Badge variant="outline" className="text-slate-500">Revoked</Badge>
                    ) : (
                      <Button variant="ghost" size="sm" onClick={() => setRevoke(k)} aria-label={`Revoke key ${k.name}`}>
                        <Trash2 aria-hidden /> Revoke
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      <Dialog open={created !== null} onOpenChange={(o) => !o && setCreated(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Copy your new API key</DialogTitle>
            <DialogDescription>{created?.name}</DialogDescription>
          </DialogHeader>
          <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
            This is the only time the full key is shown. Store it somewhere safe now; it cannot be retrieved later.
          </p>
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 break-all rounded-md bg-muted px-3 py-2 font-mono text-xs">{created?.key}</code>
            {created && <CopyButton text={created.key} label="Copy API key" />}
          </div>
          <DialogFooter><Button onClick={() => setCreated(null)}>I have saved it</Button></DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={revoke !== null} onOpenChange={(o) => !o && setRevoke(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Revoke this key?</DialogTitle>
            <DialogDescription>Applications using {revoke?.name} will stop being able to report. This cannot be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRevoke(null)}>Cancel</Button>
            <Button variant="destructive" onClick={doRevoke}>Revoke key</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export default function ConnectorsPage() {
  const { user } = useAuth();
  const perms = can(user?.role);
  const { data, error, loading, refetch } = useApi<Connector[]>("/connectors");

  return (
    <>
      <PageHeader title="Connectors" description="Bring AI systems into the inventory from code repositories and from applications that report themselves." />
      {error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : loading || !data ? (
        <LoadingRows rows={3} />
      ) : (
        <div className="space-y-6">
          <ScanCard connectors={data} canWrite={perms.write} />
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><Gauge className="size-4" aria-hidden /> Monitoring SDK</CardTitle>
              <CardDescription>Applications report themselves and their model usage, so systems nobody wrote down still show up.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="space-y-1.5">
                <Label htmlFor="ingest-url">Ingest endpoint</Label>
                <div className="flex items-center gap-2">
                  <Input id="ingest-url" readOnly className="font-mono text-xs" value={`${API_URL}/ingest/systems`} />
                  <CopyButton text={`${API_URL}/ingest/systems`} label="Copy ingest endpoint" />
                </div>
                <p className="text-xs text-muted-foreground">Send your API key in the <code className="font-mono">X-Truvan-Key</code> header.</p>
              </div>
              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="text-sm font-medium">Python example</span>
                  <CopyButton text={SNIPPET} label="Copy Python example" />
                </div>
                <pre className="overflow-x-auto rounded-lg bg-slate-900 p-4 text-xs leading-relaxed text-slate-100"><code>{SNIPPET}</code></pre>
              </div>
              {perms.admin ? (
                <KeysPanel />
              ) : (
                <p className="rounded-lg bg-muted px-3 py-2.5 text-sm text-muted-foreground">API keys are managed by administrators.</p>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}
