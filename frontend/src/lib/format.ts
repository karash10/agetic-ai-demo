export function parseDate(iso?: string | null): Date | null {
  if (!iso) return null;
  const hasTz = /([zZ]|[+-]\d\d:?\d\d)$/.test(iso);
  const d = new Date(hasTz ? iso : iso + "Z");
  return isNaN(d.getTime()) ? null : d;
}

export function relativeTime(iso?: string | null, now: number = Date.now()): string {
  const d = parseDate(iso);
  if (!d) return "-";
  const s = Math.round((now - d.getTime()) / 1000);
  if (s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h}h ago`;
  const days = Math.round(h / 24);
  if (days < 30) return `${days}d ago`;
  return d.toLocaleDateString();
}

export function absoluteTime(iso?: string | null): string {
  const d = parseDate(iso);
  return d ? d.toLocaleString() : "";
}

export function formatBytes(n?: number | null): string {
  if (n == null) return "-";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function pct(n?: number | null, digits = 0): string {
  if (n == null || Number.isNaN(n)) return "n/a";
  return `${(n * 100).toFixed(digits)}%`;
}

export function num(n?: number | null): string {
  if (n == null) return "n/a";
  return Number.isInteger(n) ? n.toLocaleString() : n.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

const ACTION_LABELS: Record<string, string> = {
  "auth.login": "Signed in",
  "auth.logout": "Signed out",
  "review.approve": "Review approved",
  "review.reject": "Review rejected",
  "review.edit": "Review edited",
  "document.upload": "Document uploaded",
  "document.uploaded": "Document uploaded",
  "document.extracted": "Document processed",
  "document.failed": "Document processing failed",
  "check.run": "Governance check run",
  "connector.scan": "Repository scanned",
  "sdk.ingest": "SDK report received",
  "apikey.create": "API key created",
  "apikey.revoke": "API key revoked",
};

export function humanAction(action: string): string {
  if (ACTION_LABELS[action]) return ACTION_LABELS[action];
  const [group, ...rest] = action.split(/[._]/);
  const tail = rest.join(" ");
  const text = tail ? `${capitalize(group)} ${tail}` : capitalize(group);
  return text.replace(/_/g, " ");
}

export function actionGroup(action: string): string {
  const g = action.split(".")[0];
  if (g === "sdk" || g === "apikey" || g === "ingest") return "sdk";
  if (["auth", "document", "review", "check", "connector"].includes(g)) return g;
  return "other";
}

export function capitalize(s: string): string {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

const RULE_TITLES: Record<string, string> = {
  R1_owner_missing: "Owner missing",
  R2_no_oversight_high_risk: "High-risk system without human oversight",
  R3_no_human_route: "Customer-facing without a route to a human",
  NOT_IN_REGISTER: "Not in the AI register (shadow AI)",
  RISK_MISCLASSIFIED: "Risk tier looks too low",
  SOURCE_CONFLICT_RISK: "Sources disagree on risk tier",
  SOURCE_CONFLICT_CUSTOMER_FACING: "Sources disagree on customer-facing",
  SOURCE_CONFLICT_VENDOR: "Sources disagree on vendor",
  SOURCE_CONFLICT_OVERSIGHT: "Sources disagree on human oversight",
  SECRET_IN_CODE: "Hardcoded credential in code",
};

export function ruleTitle(rule: string): string {
  if (RULE_TITLES[rule]) return RULE_TITLES[rule];
  if (rule.startsWith("SOURCE_CONFLICT_")) {
    return `Sources disagree on ${rule.replace("SOURCE_CONFLICT_", "").toLowerCase().replace(/_/g, " ")}`;
  }
  return capitalize(rule.replace(/^R\d+_/, "").replace(/_/g, " ").toLowerCase());
}

export const SOURCE_LABELS: Record<string, string> = {
  register: "Register",
  document: "Policy doc",
  code: "Code scan",
  sdk: "SDK",
};
export const SOURCE_ORDER = ["register", "document", "code", "sdk"] as const;

export function sourceLabel(s: string): string {
  return SOURCE_LABELS[s] ?? capitalize(s);
}
