"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { Check, ChevronDown, Lock, Pencil, X, CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { ConfidenceMeter, ConflictBadge, SeverityBadge, StatusBadge } from "@/components/app/badges";
import { EmptyState, ErrorState, Gated, LoadingRows, PageHeader, TimeAgo } from "@/components/app/common";
import { REVIEWS_CHANGED } from "@/components/app/app-shell";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { can, READ_ONLY_REASON } from "@/lib/permissions";
import { ruleTitle, sourceLabel } from "@/lib/format";
import { notifyError } from "@/lib/notify";
import { cn } from "@/lib/utils";
import type { ReviewItem, ReviewSummary, Severity } from "@/lib/types";

const TABS = [
  { id: "attention", label: "Needs attention", status: "pending,escalated" },
  { id: "decided", label: "Decided", status: "approved,rejected,edited" },
  { id: "auto", label: "Auto-accepted", status: "auto_accepted" },
  { id: "superseded", label: "Superseded", status: "superseded" },
] as const;

const SEV_ITEMS = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
];

type Action = { item: ReviewItem; kind: "reject" | "edit" } | null;

function Why({ item }: { item: ReviewItem }) {
  const [open, setOpen] = React.useState(false);
  const id = `why-${item.id}`;
  const req = item.evidence?.requirement;
  const sources = Object.entries(item.evidence?.sources ?? {});
  return (
    <div className="mt-3">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-1 rounded text-sm font-medium text-primary outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} aria-hidden /> Why am I seeing this?
      </button>
      {open && (
        <div id={id} className="mt-2 space-y-4 rounded-lg bg-muted/60 p-4 text-sm">
          {item.routing_reason && (
            <div>
              <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Why it needs a person</h4>
              <p>{item.routing_reason}</p>
            </div>
          )}
          <div>
            <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Policy requirement</h4>
            {req && "baseline" in req ? (
              <p>Baseline rule (no matching policy requirement){req.note ? `. ${req.note}` : ""}</p>
            ) : req ? (
              <div>
                <p><Badge variant="secondary" className="mr-2">{req.id}</Badge>{req.text}</p>
                {req.quote && <blockquote className="mt-1 border-l-2 border-indigo-200 pl-3 text-slate-600">&ldquo;{req.quote}&rdquo;</blockquote>}
              </div>
            ) : (
              <p>Baseline rule (no matching policy requirement)</p>
            )}
          </div>
          {sources.length > 0 && (
            <div>
              <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Evidence</h4>
              <ul className="space-y-2">
                {sources.map(([src, e]) => (
                  <li key={src}>
                    <div className="font-medium">
                      {sourceLabel(src)} {e.ref && <span className="font-normal text-muted-foreground">({e.ref})</span>}
                    </div>
                    {e.quote && <blockquote className="border-l-2 border-slate-300 pl-3 text-slate-600">&ldquo;{e.quote}&rdquo;</blockquote>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function ReviewCard({
  item,
  focused,
  canDecide,
  isAdmin,
  busy,
  onApprove,
  onAction,
}: {
  item: ReviewItem;
  focused: boolean;
  canDecide: boolean;
  isAdmin: boolean;
  busy: boolean;
  onApprove: (i: ReviewItem) => void;
  onAction: (a: NonNullable<Action>) => void;
}) {
  const ref = React.useRef<HTMLElement>(null);
  const { user } = useAuth();
  const who = item.decided_by ? (String(item.decided_by) === String(user?.id) ? "you" : `user ${String(item.decided_by).slice(0, 8)}`) : null;
  React.useEffect(() => {
    if (focused) ref.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focused]);

  const open = item.status === "pending" || item.status === "escalated";
  const needsAdmin = item.status === "escalated" && !isAdmin;
  const reason = !canDecide ? READ_ONLY_REASON : needsAdmin ? "This item was escalated and needs an administrator to decide." : null;

  return (
    <article
      ref={ref}
      id={`review-${item.id}`}
      aria-label={`${ruleTitle(item.rule_id)} for ${item.system_name ?? item.system_key ?? "unknown system"}`}
      className={cn("rounded-xl border bg-card p-5 shadow-xs", focused && "ring-2 ring-primary ring-offset-2")}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-muted-foreground">{item.system_name ?? item.system_key ?? "Unknown system"}</p>
          <h2 className="text-base font-semibold">{ruleTitle(item.rule_id)}</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={item.severity} />
          {item.conflict && <ConflictBadge />}
          <Badge variant="outline" className={item.origin === "llm" ? "border-indigo-200 bg-indigo-50 text-indigo-700" : "text-slate-600"}>
            {item.origin === "llm" ? "AI judge" : "Rule"}
          </Badge>
          {!open && <StatusBadge status={item.status} />}
          {item.status === "escalated" && (
            <Badge variant="outline" className="border-red-200 text-red-700">Escalated</Badge>
          )}
        </div>
      </div>

      <p className="mt-3 text-sm">{item.message}</p>
      <div className="mt-3 flex items-center gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-2">Confidence <ConfidenceMeter value={item.confidence} /></span>
        <TimeAgo iso={item.created_at} />
      </div>

      <Why item={item} />

      {open ? (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t pt-4">
          <Gated reason={reason}>
            <Button size="sm" onClick={() => onApprove(item)} disabled={busy}>
              <Check aria-hidden /> Approve
            </Button>
          </Gated>
          <Gated reason={reason}>
            <Button size="sm" variant="outline" onClick={() => onAction({ item, kind: "reject" })} disabled={busy}>
              <X aria-hidden /> Reject
            </Button>
          </Gated>
          <Gated reason={reason}>
            <Button size="sm" variant="outline" onClick={() => onAction({ item, kind: "edit" })} disabled={busy}>
              <Pencil aria-hidden /> Edit
            </Button>
          </Gated>
          {needsAdmin && canDecide && (
            <span className="ml-1 inline-flex items-center gap-1 text-sm font-medium text-red-700">
              <Lock className="size-3.5" aria-hidden /> Needs admin
            </span>
          )}
        </div>
      ) : (
        item.decided_at && (
          <div className="mt-4 rounded-lg bg-muted/60 p-3 text-sm">
            <p>
              <span className="font-medium capitalize">{item.status.replace(/_/g, " ")}</span>
              {who ? ` by ${who}` : ""} <TimeAgo iso={item.decided_at} />
            </p>
            {item.decision_reason && <p className="mt-1 text-muted-foreground">Reason: {item.decision_reason}</p>}
            {item.edited_value && (
              <p className="mt-1 text-muted-foreground">
                Changed to: {[item.edited_value.severity && `severity ${item.edited_value.severity}`, item.edited_value.message && `"${item.edited_value.message}"`].filter(Boolean).join(", ")}
              </p>
            )}
          </div>
        )
      )}
    </article>
  );
}

function ReviewInner() {
  const { user } = useAuth();
  const perms = can(user?.role);
  const params = useSearchParams();
  const focus = params.get("focus");
  const [userTab, setTab] = React.useState<(typeof TABS)[number]["id"] | null>(null);
  const focusLookup = useApi<ReviewItem>(focus ? `/reviews/${focus}` : null);
  const focusStatus = focusLookup.data?.status;
  const focusTab = focusStatus ? (TABS.find((t) => (t.status.split(",") as string[]).includes(focusStatus))?.id ?? null) : null;
  const tab = userTab ?? focusTab ?? "attention";
  const current = TABS.find((t) => t.id === tab)!;
  const list = useApi<ReviewItem[]>("/reviews", { query: { status: current.status } });
  const summary = useApi<ReviewSummary>("/reviews/summary");
  const [action, setAction] = React.useState<Action>(null);
  const [busyId, setBusyId] = React.useState<string | number | null>(null);
  const [reason, setReason] = React.useState("");
  const [severity, setSeverity] = React.useState<string>("medium");
  const [message, setMessage] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);

  async function decide(item: ReviewItem, body: Record<string, unknown>, okMsg: string) {
    setBusyId(item.id);
    try {
      await api(`/reviews/${item.id}/decision`, { method: "POST", body });
      toast.success(okMsg);
      setAction(null);
      window.dispatchEvent(new Event(REVIEWS_CHANGED));
    } catch (e) {
      notifyError(e);
    } finally {
      setBusyId(null);
      void list.refetch();
      void summary.refetch();
    }
  }

  function openAction(a: NonNullable<Action>) {
    setReason("");
    setMessage("");
    setSeverity(a.item.severity);
    setAction(a);
  }

  async function submitAction() {
    if (!action) return;
    if (action.kind === "reject" && !reason.trim()) return;
    setSubmitting(true);
    if (action.kind === "reject") {
      await decide(action.item, { decision: "reject", reason: reason.trim() }, "Finding rejected");
    } else {
      const edited: { severity?: Severity; message?: string } = {};
      if (severity !== action.item.severity) edited.severity = severity as Severity;
      if (message.trim()) edited.message = message.trim();
      await decide(
        action.item,
        { decision: "edit", edited, ...(reason.trim() ? { reason: reason.trim() } : {}) },
        "Finding edited",
      );
    }
    setSubmitting(false);
  }

  const counts = summary.data?.by_status ?? {};
  const tabCount = (id: string) => {
    if (id === "attention") return summary.data?.open;
    if (id === "decided") return (counts.approved ?? 0) + (counts.rejected ?? 0) + (counts.edited ?? 0);
    if (id === "auto") return counts.auto_accepted;
    return counts.superseded;
  };

  return (
    <>
      <PageHeader
        title="Review"
        description="Each item is something the checks flagged. Read the evidence, then approve, reject or edit. Every decision is recorded in the audit log."
      />
      <Tabs value={tab} onValueChange={(v) => setTab(v as typeof tab)} className="mb-5">
        <TabsList className="h-auto flex-wrap">
          {TABS.map((t) => (
            <TabsTrigger key={t.id} value={t.id}>
              {t.label}
              {tabCount(t.id) != null && <span className="ml-1.5 text-xs text-muted-foreground tabular-nums">{tabCount(t.id)}</span>}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      {list.error ? (
        <ErrorState error={list.error} onRetry={list.refetch} />
      ) : list.loading ? (
        <LoadingRows rows={3} />
      ) : (list.data ?? []).length === 0 ? (
        <EmptyState
          icon={<CheckCircle2 className="size-8 text-emerald-600" aria-hidden />}
          title={tab === "attention" ? "Nothing needs your attention" : "Nothing here yet"}
          description={tab === "attention" ? "All findings have been reviewed. Run a governance check from the dashboard to look for new ones." : undefined}
        />
      ) : (
        <div className="space-y-4">
          {(list.data ?? []).map((item) => (
            <ReviewCard
              key={item.id}
              item={item}
              focused={focus === String(item.id)}
              canDecide={perms.write}
              isAdmin={perms.admin}
              busy={busyId === item.id}
              onApprove={(i) => decide(i, { decision: "approve" }, "Finding approved")}
              onAction={openAction}
            />
          ))}
        </div>
      )}

      <Dialog open={action !== null} onOpenChange={(o) => !o && !submitting && setAction(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{action?.kind === "reject" ? "Reject this finding" : "Edit this finding"}</DialogTitle>
            <DialogDescription>
              {action ? `${ruleTitle(action.item.rule_id)} - ${action.item.system_name ?? action.item.system_key}` : ""}
            </DialogDescription>
          </DialogHeader>
          <form
            id="decision-form"
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              void submitAction();
            }}
          >
            {action?.kind === "edit" && (
              <>
                <div className="space-y-1.5">
                  <Label htmlFor="edit-sev">Severity</Label>
                  <Select items={SEV_ITEMS} value={severity} onValueChange={(v) => setSeverity(v ?? severity)}>
                    <SelectTrigger id="edit-sev" className="w-40"><SelectValue /></SelectTrigger>
                    <SelectContent>{SEV_ITEMS.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}</SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="edit-msg">New message (optional)</Label>
                  <Textarea id="edit-msg" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} placeholder={action.item.message} />
                </div>
              </>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="reason">{action?.kind === "reject" ? "Reason (required)" : "Reason (optional)"}</Label>
              <Textarea
                id="reason"
                rows={3}
                required={action?.kind === "reject"}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={action?.kind === "reject" ? "Why is this not a real issue?" : "Why are you changing it?"}
              />
            </div>
          </form>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAction(null)} disabled={submitting}>Cancel</Button>
            <Button type="submit" form="decision-form" disabled={submitting || (action?.kind === "reject" && !reason.trim())}>
              {action?.kind === "reject" ? "Reject finding" : "Save changes"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function ReviewPage() {
  return (
    <React.Suspense fallback={<LoadingRows rows={3} />}>
      <ReviewInner />
    </React.Suspense>
  );
}
