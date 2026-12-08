"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Boxes,
  FileText,
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu,
  Plug,
  ScrollText,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/hooks/use-api";
import { ROLE_LABELS } from "@/lib/permissions";
import type { ReviewSummary } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Logo } from "./logo";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/inventory", label: "Inventory", icon: Boxes },
  { href: "/review", label: "Review", icon: ListChecks, badge: true },
  { href: "/connectors", label: "Connectors", icon: Plug },
  { href: "/audit", label: "Audit log", icon: ScrollText },
  { href: "/observability", label: "Observability", icon: Activity },
  { href: "/evals", label: "Evals", icon: FlaskConical },
];

export const REVIEWS_CHANGED = "truvan:reviews-changed";

function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const summary = useApi<ReviewSummary>("/reviews/summary", { refreshMs: 30000 });
  const { refetch } = summary;
  React.useEffect(() => {
    const h = () => void refetch();
    window.addEventListener(REVIEWS_CHANGED, h);
    return () => window.removeEventListener(REVIEWS_CHANGED, h);
  }, [refetch]);

  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5 px-3">
      {NAV.map((n) => {
        const active = pathname === n.href || pathname.startsWith(n.href + "/");
        const Icon = n.icon;
        return (
          <Link
            key={n.href}
            href={n.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium outline-none transition-colors focus-visible:ring-3 focus-visible:ring-ring/50",
              active ? "bg-accent text-accent-foreground" : "text-slate-600 hover:bg-slate-100 hover:text-foreground",
            )}
          >
            <Icon className="size-4" aria-hidden />
            <span className="flex-1">{n.label}</span>
            {n.badge && summary.data && summary.data.open > 0 && (
              <Badge className="h-5 min-w-5 justify-center rounded-full px-1.5 text-[11px]" aria-label={`${summary.data.open} open reviews`}>
                {summary.data.open}
              </Badge>
            )}
          </Link>
        );
      })}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, tenant, logout } = useAuth();
  const [open, setOpen] = React.useState(false);

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 hidden w-60 flex-col border-r bg-card lg:flex">
        <div className="px-5 py-5">
          <Logo />
        </div>
        <NavList />
        <div className="mt-auto px-5 py-4 text-xs text-muted-foreground">Demo build</div>
      </aside>

      <div className="lg:pl-60">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-background/90 px-4 backdrop-blur lg:px-8">
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger render={<Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation menu" />}>
              <Menu />
            </SheetTrigger>
            <SheetContent side="left" className="w-64 px-0 sm:max-w-64">
              <SheetTitle className="sr-only">Navigation</SheetTitle>
              <div className="px-5 pt-2">
                <Logo />
              </div>
              <NavList onNavigate={() => setOpen(false)} />
            </SheetContent>
          </Sheet>
          <div className="min-w-0 flex-1 truncate text-sm font-medium">{tenant ? tenant.name : <Skeleton className="h-4 w-32" />}</div>
          {user && (
            <>
              <Badge variant="outline" className="border-indigo-200 bg-indigo-50 text-indigo-700">
                {ROLE_LABELS[user.role] ?? user.role}
              </Badge>
              <span className="hidden text-sm text-muted-foreground sm:inline">{user.email}</span>
            </>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={logout}
          >
            <LogOut aria-hidden /> Sign out
          </Button>
        </header>
        <main className="mx-auto w-full max-w-6xl px-4 py-8 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
