"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Loader2, ShieldCheck, ListChecks, ScrollText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Logo } from "@/components/app/logo";
import { useAuth } from "@/lib/auth";

const DEMOS = [
  { label: "Admin", email: "admin@acme.test", hint: "Full access" },
  { label: "Consultant", email: "consultant@acme.test", hint: "Upload, scan, review" },
  { label: "Client viewer", email: "viewer@acme.test", hint: "Read-only" },
];

export default function LoginPage() {
  const { user, loading, login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [busy, setBusy] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!loading && user) router.replace("/dashboard");
  }, [loading, user, router]);

  async function doLogin(e: string, p: string, tag: string) {
    setBusy(tag);
    setError(null);
    try {
      await login(e, p);
      router.replace("/dashboard");
    } catch (err) {
      setError((err as Error).message);
      setBusy(null);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-gradient-to-br from-indigo-600 to-violet-700 p-12 text-white lg:flex">
        <div className="flex items-center gap-2 text-lg font-semibold">AI Governance</div>
        <div className="max-w-md space-y-6">
          <h2 className="text-3xl font-semibold leading-tight">Know every AI system you run, and whether it follows your policy.</h2>
          <ul className="space-y-3 text-sm text-indigo-100">
            <li className="flex gap-3"><ShieldCheck className="size-5 shrink-0" aria-hidden /> Find AI systems that are not on your register.</li>
            <li className="flex gap-3"><ListChecks className="size-5 shrink-0" aria-hidden /> Review issues with the evidence in front of you.</li>
            <li className="flex gap-3"><ScrollText className="size-5 shrink-0" aria-hidden /> Keep a tamper-evident record of every decision.</li>
          </ul>
        </div>
        <p className="text-xs text-indigo-200">Demo environment. Sample data only.</p>
      </div>

      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm space-y-6">
          <Logo />
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
            <p className="mt-1 text-sm text-muted-foreground">Use a demo account or your own credentials.</p>
          </div>

          <div className="space-y-2" role="group" aria-label="Demo accounts">
            {DEMOS.map((d) => (
              <Button
                key={d.email}
                variant="outline"
                className="h-auto w-full justify-between px-3 py-2.5"
                disabled={busy !== null}
                onClick={() => doLogin(d.email, "demo1234", d.email)}
              >
                <span className="font-medium">Sign in as {d.label}</span>
                <span className="flex items-center gap-2 text-xs font-normal text-muted-foreground">
                  {busy === d.email ? <Loader2 className="size-3.5 animate-spin" aria-label="Signing in" /> : d.hint}
                </span>
              </Button>
            ))}
          </div>

          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <Separator className="flex-1" /> or <Separator className="flex-1" />
          </div>

          <form
            className="space-y-4"
            onSubmit={(ev) => {
              ev.preventDefault();
              void doLogin(email, password, "form");
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="email">Email</Label>
              <Input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="password">Password</Label>
              <Input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
            {error && (
              <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </p>
            )}
            <Button type="submit" className="w-full" disabled={busy !== null}>
              {busy === "form" && <Loader2 className="animate-spin" aria-hidden />} Sign in
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
