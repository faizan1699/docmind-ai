"use client";

import {
  BookOpen,
  Boxes,
  BrainCircuit,
  Files,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Settings,
  Sparkles,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { logout } from "@/lib/auth";
import { cn, initials } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";

import { Button, Spinner } from "@/components/ui";

const navigation = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/documents", label: "Library", icon: Files },
  { href: "/chat", label: "Chat", icon: MessageSquareText },
  { href: "/collections", label: "Collections", icon: Boxes },
  { href: "/tools", label: "AI tools", icon: BrainCircuit },
  { href: "/settings", label: "Settings", icon: Settings },
];

function Brand() {
  return (
    <Link href="/dashboard" className="flex items-center gap-2.5 px-2">
      <span className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-400 to-sky-400 text-slate-950 shadow-lg shadow-brand-950/40">
        <Sparkles className="size-4.5" strokeWidth={2.4} />
      </span>
      <span>
        <span className="block text-sm font-semibold tracking-tight text-white">DocMind AI</span>
        <span className="block text-[10px] uppercase tracking-[0.2em] text-slate-500">
          Document intelligence
        </span>
      </span>
    </Link>
  );
}

export function ProtectedShell({ children }: { children: React.ReactNode }) {
  const status = useAuthStore((state) => state.status);
  const user = useAuthStore((state) => state.user);
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (status === "unauthenticated") {
      const next = encodeURIComponent(pathname);
      router.replace(`/login?next=${next}`);
    }
  }, [pathname, router, status]);

  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  if (status !== "authenticated" || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="flex items-center gap-3 text-sm text-slate-400">
          <Spinner />
          Preparing your workspace…
        </div>
      </div>
    );
  }

  const handleLogout = async () => {
    await logout();
    queryClient.clear();
    useAuthStore.getState().setUnauthenticated();
    router.replace("/login");
  };

  const nav = (
    <nav className="space-y-1">
      {navigation.map((item) => {
        const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
        return (
          <Link
            className={cn(
              "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
              active
                ? "bg-brand-500/15 text-white shadow-inner shadow-brand-400/5"
                : "text-slate-400 hover:bg-white/[0.05] hover:text-slate-100",
            )}
            href={item.href}
            key={item.href}
          >
            <item.icon
              className={cn(
                "size-4.5 transition",
                active ? "text-brand-300" : "text-slate-500 group-hover:text-slate-300",
              )}
            />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="py-5">
        <Brand />
      </div>
      <div className="mt-3 flex-1 px-3">{nav}</div>
      <div className="border-t border-white/[0.06] p-3">
        <div className="flex items-center gap-3 rounded-xl px-2 py-2">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-slate-700 to-slate-800 text-xs font-semibold text-white ring-1 ring-white/10">
            {initials(user.name)}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-slate-100">{user.name}</p>
            <p className="truncate text-xs text-slate-500">{user.email}</p>
          </div>
          <button
            aria-label="Sign out"
            className="rounded-lg p-1.5 text-slate-500 transition hover:bg-white/10 hover:text-rose-300"
            onClick={handleLogout}
            title="Sign out"
            type="button"
          >
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-white/[0.06] bg-slate-950/55 backdrop-blur-xl lg:block">
        {sidebar}
      </aside>

      <div className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-white/[0.06] bg-slate-950/70 px-4 backdrop-blur-xl lg:hidden">
        <Brand />
        <button
          aria-label="Open navigation"
          className="rounded-xl border border-white/10 p-2 text-slate-300"
          onClick={() => setMobileOpen(true)}
          type="button"
        >
          <Menu className="size-5" />
        </button>
      </div>

      {mobileOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            aria-label="Close navigation"
            className="absolute inset-0 bg-slate-950/75 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
            type="button"
          />
          <div className="absolute inset-y-0 left-0 w-72 border-r border-white/10 bg-slate-950/95 p-3 shadow-2xl">
            <div className="flex justify-end">
              <Button onClick={() => setMobileOpen(false)} size="sm" variant="ghost">
                <X className="size-4" />
              </Button>
            </div>
            {sidebar}
          </div>
        </div>
      ) : null}

      <main className="lg:pl-64">
        <div className="mx-auto min-h-screen w-full max-w-7xl px-4 py-7 sm:px-6 lg:px-9 lg:py-9">
          {children}
        </div>
      </main>
    </div>
  );
}

export function BrandMark() {
  return (
    <span className="flex size-10 items-center justify-center rounded-2xl bg-white/5 ring-1 ring-white/10">
      <BookOpen className="size-5 text-brand-300" />
    </span>
  );
}
