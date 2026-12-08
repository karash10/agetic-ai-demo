"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { api, setUnauthorizedHandler, tokenStore } from "./api";
import type { LoginResponse, MeResponse, Tenant, User } from "./types";

interface AuthState {
  user: User | null;
  tenant: Tenant | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = React.createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = React.useState<User | null>(null);
  const [tenant, setTenant] = React.useState<Tenant | null>(null);
  const [loading, setLoading] = React.useState(true);

  const logout = React.useCallback(() => {
    tokenStore.clear();
    setUser(null);
    setTenant(null);
    router.replace("/login");
  }, [router]);

  React.useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  React.useEffect(() => {
    let cancelled = false;
    async function boot() {
      if (!tokenStore.get()) {
        setLoading(false);
        return;
      }
      try {
        const me = await api<MeResponse>("/auth/me");
        if (cancelled) return;
        setUser(me.user);
        setTenant(me.tenant);
      } catch {
        tokenStore.clear();
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void boot();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = React.useCallback(async (email: string, password: string) => {
    const res = await api<LoginResponse>("/auth/login", { method: "POST", body: { email, password }, auth: false });
    tokenStore.set(res.access_token);
    const me = await api<MeResponse>("/auth/me");
    setUser(me.user);
    setTenant(me.tenant);
  }, []);

  const value = React.useMemo(() => ({ user, tenant, loading, login, logout }), [user, tenant, loading, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
