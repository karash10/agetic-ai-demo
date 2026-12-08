import type { Role } from "./types";

export function can(role: Role | undefined) {
  const isAdmin = role === "admin";
  const isConsultant = role === "consultant";
  return {
    write: isAdmin || isConsultant,
    admin: isAdmin,
    viewAudit: isAdmin || isConsultant,
    decideEscalated: isAdmin,
  };
}

export const READ_ONLY_REASON = "Your role is read-only. Ask a consultant or admin to do this.";
export const ROLE_LABELS: Record<Role, string> = {
  admin: "Admin",
  consultant: "Consultant",
  client_viewer: "Client viewer",
};
