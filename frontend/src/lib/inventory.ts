import type { SourceKind, SystemData, SystemRow } from "./types";
import { SOURCE_ORDER } from "./format";

export const COMPARE_FIELDS: { key: "risk_tier" | "human_oversight" | "customer_facing" | "vendor" | "owner"; label: string; conflictField: boolean }[] = [
  { key: "risk_tier", label: "Risk tier", conflictField: true },
  { key: "human_oversight", label: "Human oversight", conflictField: true },
  { key: "customer_facing", label: "Customer-facing", conflictField: true },
  { key: "vendor", label: "Vendor", conflictField: true },
  { key: "owner", label: "Owner", conflictField: false },
];

export function fieldValue(d: SystemData, key: string): string | null {
  const v = (d as unknown as Record<string, unknown>)[key];
  if (v == null || v === "unknown" || v === "") return null;
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

export function sourcesOf(s: SystemRow): SourceKind[] {
  return SOURCE_ORDER.filter((k) => s.sources[k]);
}

/** Fields where at least two sources give different known values. */
export function conflictingFields(s: SystemRow): string[] {
  const out: string[] = [];
  for (const f of COMPARE_FIELDS.filter((f) => f.conflictField)) {
    const vals = new Set<string>();
    for (const k of sourcesOf(s)) {
      const v = fieldValue(s.sources[k]!.data, f.key);
      if (v != null) vals.add(f.key === "vendor" ? v.toLowerCase() : v);
    }
    if (vals.size > 1) out.push(f.label);
  }
  return out;
}

/** Best-available value across sources, register first. */
export function primary(s: SystemRow): SystemData {
  const order: SourceKind[] = ["register", "document", "code", "sdk"];
  const first = order.map((k) => s.sources[k]?.data).filter(Boolean) as SystemData[];
  const merged: SystemData = { ...(first[0] ?? { name: s.key }) };
  for (const key of ["owner", "risk_tier", "human_oversight", "customer_facing", "vendor", "purpose"] as const) {
    if (fieldValue(merged, key) == null) {
      const alt = first.find((d) => fieldValue(d, key) != null);
      if (alt) (merged as unknown as Record<string, unknown>)[key] = alt[key];
    }
  }
  return merged;
}

export function isShadow(s: SystemRow, anyRegister: boolean): boolean {
  return anyRegister && !s.sources.register;
}
