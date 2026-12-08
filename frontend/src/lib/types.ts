export type Role = "admin" | "consultant" | "client_viewer";
export type Risk = "low" | "medium" | "high" | "unknown";
export type Oversight = "none" | "partial" | "full" | "unknown";
export type Severity = "low" | "medium" | "high";
export type SourceKind = "register" | "document" | "code" | "sdk";

export interface User {
  id: string | number;
  email: string;
  role: Role;
  tenant_id: string | number;
}
export interface Tenant {
  id: string | number;
  slug: string;
  name: string;
}
export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}
export interface MeResponse {
  user: User;
  tenant: Tenant;
}

export interface Evidence {
  ref?: string | null;
  quote?: string | null;
  verified?: boolean | null;
}

export interface SystemData {
  name: string;
  owner?: string | null;
  purpose?: string | null;
  risk_tier?: Risk | null;
  data_used?: string[] | null;
  customer_facing?: boolean | null;
  human_oversight?: Oversight | null;
  vendor?: string | null;
  extras?: Record<string, unknown> | null;
  confidence?: number | null;
  evidence?: Evidence | null;
  method?: string | null;
  flags?: string[] | null;
}

export interface SourceEntry {
  version: number;
  data: SystemData;
  confidence: number | null;
  created_at: string;
}
export interface SystemRow {
  id: string | number;
  key: string;
  current_version: number;
  sources: Partial<Record<SourceKind, SourceEntry>>;
}
export interface SystemVersion {
  version: number;
  source: SourceKind;
  source_ref?: string | null;
  confidence: number | null;
  data: SystemData;
  created_at: string;
}
export interface SystemFinding {
  review_id: string | number;
  status: string;
  rule_id: string;
  severity: Severity;
  confidence: number | null;
  message: string;
}
export interface SystemDetail {
  system: { id: string | number; external_key?: string; current_version: number; created_at?: string };
  versions: SystemVersion[];
  findings: SystemFinding[];
}

export type DocStatus = "uploaded" | "parsing" | "extracted" | "failed";
export interface DocumentRow {
  id: string | number;
  filename: string;
  kind?: string | null;
  status: DocStatus;
  size?: number | null;
  size_bytes?: number | null;
  redaction_stats?: { total?: number; [k: string]: unknown } | null;
  created_at?: string | null;
  error?: string | null;
}
export interface ExtractedRequirement {
  id: string;
  text: string;
  type?: string | null;
  applies_to?: string | string[] | null;
}
export interface DocumentDetail extends DocumentRow {
  extraction?: {
    systems?: SystemData[];
    requirements?: ExtractedRequirement[];
    stats?: Record<string, unknown>;
  } | null;
}

export type ReviewStatus =
  | "pending"
  | "escalated"
  | "approved"
  | "rejected"
  | "edited"
  | "auto_accepted"
  | "superseded";

export interface ReviewEvidence {
  sources?: Record<string, { ref?: string; quote?: string; version?: number }>;
  requirement?:
    | { id?: string; text?: string; ref?: string; quote?: string; document_id?: string | number }
    | { baseline: true; note?: string };
}
export interface ReviewItem {
  id: string | number;
  status: ReviewStatus;
  escalation_level: number;
  routing_reason?: string | null;
  created_at: string;
  decided_at?: string | null;
  decided_by?: string | number | null;
  decision_reason?: string | null;
  edited_value?: { severity?: Severity; message?: string } | null;
  trace_id?: string | null;
  finding_id?: string | number;
  rule_id: string;
  origin: "rule" | "llm";
  severity: Severity;
  confidence: number | null;
  message: string;
  conflict: boolean;
  system_key?: string | null;
  system_name?: string | null;
  evidence?: ReviewEvidence | null;
}
export interface ReviewSummary {
  by_status: Record<string, number>;
  open_by_severity: Partial<Record<Severity, number>>;
  open: number;
}

export interface DashboardData {
  systems?: {
    total?: number;
    by_risk?: Record<string, number>;
    coverage?: Record<string, number>;
    shadow_ai?: number;
  };
  reviews?: ReviewSummary & { escalated?: number };
  documents?: { total?: number; extracted?: number; failed?: number; redactions?: number };
  last_check_at?: string | null;
  audit_chain?: { ok: boolean; checked: number; first_bad_id?: number | null };
  recent_activity?: {
    id?: number;
    action: string;
    created_at: string;
    entity_type?: string | null;
    entity_id?: string | number | null;
    reason?: string | null;
  }[];
  eval?: { run_at?: string; mode?: string; f1?: number; precision?: number; recall?: number } | null;
}

export interface Connector {
  id: string;
  name: string;
  source?: string;
  description?: string;
  target_hint?: string;
  token_configured?: boolean;
  options?: { value?: string; label?: string; id?: string; name?: string }[] | string[];
}
export interface ScanResult {
  stats: {
    repo?: string;
    files_scanned?: number;
    ai_usage_found?: boolean | number;
    providers?: string[];
    frameworks?: string[];
    secrets_suspected?: number;
    errors?: string[];
    rate_limit_retries?: number;
  };
  saved: { created?: number; new_versions?: number; unchanged?: number };
  systems: {
    name: string;
    vendor?: string | null;
    owner?: string | null;
    flags?: string[];
    models?: string | string[];
    evidence?: Evidence | string | null;
  }[];
}
export interface ApiKey {
  id: string | number;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at?: string | null;
  revoked_at?: string | null;
}

export interface AuditEntry {
  id: number;
  actor_id?: string | number | null;
  action: string;
  entity_type?: string | null;
  entity_id?: string | number | null;
  reason?: string | null;
  trace_id?: string | null;
  hash: string;
  created_at: string;
}
export interface AuditVerify {
  ok: boolean;
  first_bad_id?: number | null;
  checked: number;
}

export interface ObsSummary {
  status: { opentelemetry?: boolean | string; langfuse?: boolean | string; langsmith?: boolean | string; trace_content?: boolean };
  links: { grafana?: string | null; langfuse?: string | null; langsmith?: string | null; langsmith_project?: string | null };
  metrics: {
    llm_calls?: number | null;
    tokens?: number | null;
    json_repairs?: number | null;
    redactions?: number | null;
    docs_processed?: number | null;
    avg_llm_latency_s?: number | null;
  };
  recent_traces: {
    kind: "check" | "document";
    trace_id: string;
    at: string;
    count?: number | null;
    grafana_url?: string | null;
    langfuse_url?: string | null;
  }[];
}

export interface EvalCase {
  name: string;
  description?: string;
  findings: {
    tp: number;
    fp: number;
    fn: number;
    misses: { rule: string; system: string }[];
    false_positives: { rule: string; system: string }[];
  };
  extraction?: Record<string, unknown>;
  routing_agreement?: number | null;
}
export interface EvalLatest {
  available?: boolean;
  hint?: string;
  run_at?: string;
  mode?: "oracle" | "live";
  model?: string | null;
  summary?: {
    findings: { precision: number; recall: number; f1: number; tp: number; fp: number; fn: number };
    extraction?: Record<string, number | null>;
    redaction?: { pii_checked: number; leaks: number };
    routing?: { agreement: number | null };
    runtime?: { seconds?: number; llm_calls?: number; tokens?: number };
  };
  by_rule?: { rule: string; tp: number; fp: number; fn: number; precision: number | null; recall: number | null }[];
  cases?: EvalCase[];
}
export interface EvalHistoryRow {
  file: string;
  run_at: string;
  mode: string;
  model?: string | null;
  precision: number;
  recall: number;
  f1: number;
  tp: number;
  fp: number;
  fn: number;
}

export type CheckSummary = Record<string, unknown>;
