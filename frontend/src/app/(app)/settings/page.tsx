"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Database,
  KeyRound,
  LogOut,
  Mail,
  Server,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import { useRouter } from "next/navigation";

import { Badge, Button, Card, PageHeader, Skeleton } from "@/components/ui";
import { logout } from "@/lib/auth";
import { gql } from "@/lib/graphql";
import type { User } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";

const SERVICE_QUERY = `
  query SettingsService {
    serviceInfo { name version environment apiStyle }
  }
`;

type ServiceInfo = { name: string; version: string; environment: string; apiStyle: string };

export default function SettingsPage() {
  const user = useAuthStore((state) => state.user) as User | null;
  const router = useRouter();
  const queryClient = useQueryClient();

  const serviceQuery = useQuery({
    queryKey: ["service-info"],
    queryFn: () => gql<{ serviceInfo: ServiceInfo }>(SERVICE_QUERY),
  });

  const handleLogout = async () => {
    await logout();
    queryClient.clear();
    useAuthStore.getState().setUnauthenticated();
    router.replace("/login");
  };

  return (
    <>
      <PageHeader
        description="Your account, session model and workspace connection."
        eyebrow="Settings"
        title="Workspace settings"
      />

      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        <div className="space-y-5">
          <Card className="p-6">
            <div className="flex items-start gap-4">
              <div className="flex size-14 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500/30 to-sky-500/20 text-lg font-semibold text-white ring-1 ring-white/10">
                {user?.name
                  .split(/\s+/)
                  .slice(0, 2)
                  .map((part) => part[0]?.toUpperCase())
                  .join("") ?? "DM"}
              </div>
              <div className="min-w-0 flex-1">
                <h2 className="text-lg font-semibold text-white">{user?.name}</h2>
                <p className="mt-0.5 text-sm text-slate-400">{user?.email}</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <Badge tone="brand">{user?.role ?? "USER"}</Badge>
                  <Badge tone="success">
                    <CheckCircle2 className="size-3" /> Active
                  </Badge>
                </div>
              </div>
            </div>
            <div className="mt-6 grid gap-3 sm:grid-cols-2">
              <InfoRow icon={<Mail className="size-4" />} label="Email" value={user?.email ?? "—"} />
              <InfoRow
                icon={<UserRound className="size-4" />}
                label="Member since"
                value={user ? formatDate(user.created_at) : "—"}
              />
            </div>
          </Card>

          <Card className="p-6">
            <div className="flex items-center gap-3">
              <span className="flex size-9 items-center justify-center rounded-xl bg-emerald-400/10 text-emerald-300">
                <ShieldCheck className="size-4.5" />
              </span>
              <div>
                <h2 className="text-sm font-semibold text-white">Session security</h2>
                <p className="text-[11px] text-slate-500">How DocMind keeps your account safe</p>
              </div>
            </div>
            <div className="mt-5 space-y-4">
              {[
                {
                  icon: <KeyRound className="size-4" />,
                  title: "Access tokens stay in memory",
                  detail:
                    "They are never written to localStorage or a readable cookie, so page scripts cannot recover them after a reload.",
                },
                {
                  icon: <ShieldCheck className="size-4" />,
                  title: "Rotating refresh cookie",
                  detail:
                    "A short-lived access token is renewed through an HttpOnly, SameSite=Lax refresh cookie. Reuse is detected and revoked.",
                },
                {
                  icon: <Database className="size-4" />,
                  title: "Owner-scoped resources",
                  detail:
                    "Documents, conversations, collections, chunks and citations are filtered by owner on every query.",
                },
              ].map((row) => (
                <div className="flex gap-3" key={row.title}>
                  <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-white/[0.04] text-slate-400">
                    {row.icon}
                  </span>
                  <div>
                    <p className="text-xs font-medium text-slate-200">{row.title}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-500">{row.detail}</p>
                  </div>
                </div>
              ))}
            </div>
            <Button className="mt-5" onClick={handleLogout} variant="secondary">
              <LogOut className="size-4" />
              Sign out
            </Button>
          </Card>
        </div>

        <div className="space-y-5">
          <Card className="p-6">
            <div className="flex items-center gap-3">
              <span className="flex size-9 items-center justify-center rounded-xl bg-sky-400/10 text-sky-300">
                <Server className="size-4.5" />
              </span>
              <div>
                <h2 className="text-sm font-semibold text-white">API connection</h2>
                <p className="text-[11px] text-slate-500">Same-origin proxy to FastAPI</p>
              </div>
            </div>
            {serviceQuery.isLoading ? (
              <div className="mt-5 space-y-2">
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
              </div>
            ) : serviceQuery.isError ? (
              <p className="mt-5 rounded-xl border border-amber-400/20 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                The API status could not be read. The web app may still work if only the public
                service query is unavailable.
              </p>
            ) : (
              <div className="mt-5 space-y-3">
                <InfoRow
                  label="Service"
                  value={`${serviceQuery.data?.serviceInfo.name} ${serviceQuery.data?.serviceInfo.version}`}
                />
                <InfoRow
                  label="Environment"
                  value={serviceQuery.data?.serviceInfo.environment ?? "—"}
                />
                <InfoRow
                  label="API style"
                  value={serviceQuery.data?.serviceInfo.apiStyle ?? "—"}
                />
                <InfoRow label="GraphQL" value="/graphql" mono />
                <InfoRow label="REST" value="/api/v1" mono />
              </div>
            )}
          </Card>

          <Card className="p-6">
            <h2 className="text-sm font-semibold text-white">Workspace policy</h2>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              DocMind answers only from indexed document text. If retrieval confidence is too low,
              the assistant refuses instead of guessing. Citations are validated against the chunks
              that were actually supplied to the model.
            </p>
            <div className="mt-4 space-y-2 rounded-xl border border-white/[0.06] bg-slate-950/40 p-3 text-[11px] text-slate-400">
              <p className="flex justify-between gap-4">
                <span>Grounded answers</span>
                <span className="text-emerald-300">Enforced</span>
              </p>
              <p className="flex justify-between gap-4">
                <span>Citation validation</span>
                <span className="text-emerald-300">Enforced</span>
              </p>
              <p className="flex justify-between gap-4">
                <span>Cross-workspace access</span>
                <span className="text-emerald-300">Blocked</span>
              </p>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}

function InfoRow({
  label,
  value,
  icon,
  mono,
}: {
  label: string;
  value: string;
  icon?: React.ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2.5">
      <span className="flex items-center gap-2 text-xs text-slate-500">
        {icon}
        {label}
      </span>
      <span className={`truncate text-xs text-slate-200 ${mono ? "font-mono" : ""}`}>{value}</span>
    </div>
  );
}
