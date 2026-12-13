import { Check, Sparkles } from "lucide-react";
import Link from "next/link";

export function AuthShell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
  footer: React.ReactNode;
}) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_0.95fr]">
      <div className="relative hidden overflow-hidden border-r border-white/[0.06] p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="hero-grid pointer-events-none absolute inset-0" />
        <Link className="relative flex items-center gap-2.5" href="/">
          <span className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-400 to-sky-400 text-slate-950">
            <Sparkles className="size-4.5" strokeWidth={2.4} />
          </span>
          <span className="text-sm font-semibold tracking-tight text-white">DocMind AI</span>
        </Link>

        <div className="relative max-w-md">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-brand-300">
            Evidence-first AI
          </p>
          <h2 className="mt-4 text-4xl font-semibold leading-tight tracking-tight text-white">
            Read less.
            <br />
            Understand more.
          </h2>
          <p className="mt-4 text-sm leading-relaxed text-slate-400">
            Ask questions across your PDFs and get streamed answers with citations that open the
            exact page. No black boxes, no invented sources.
          </p>
          <div className="mt-8 space-y-3">
            {[
              "Hybrid semantic + keyword retrieval",
              "Validated page-level citations",
              "Collections, summaries and study tools",
            ].map((item) => (
              <div className="flex items-center gap-2.5 text-sm text-slate-300" key={item}>
                <span className="flex size-5 items-center justify-center rounded-full bg-emerald-400/10">
                  <Check className="size-3 text-emerald-300" />
                </span>
                {item}
              </div>
            ))}
          </div>
        </div>

        <p className="relative text-xs text-slate-600">Private by construction · Owner-scoped</p>
      </div>

      <div className="flex items-center justify-center px-5 py-12 sm:px-10">
        <div className="w-full max-w-sm">
          <Link className="mb-10 flex items-center gap-2.5 lg:hidden" href="/">
            <span className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-400 to-sky-400 text-slate-950">
              <Sparkles className="size-4.5" strokeWidth={2.4} />
            </span>
            <span className="text-sm font-semibold text-white">DocMind AI</span>
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight text-white">{title}</h1>
          <p className="mt-2 text-sm text-slate-400">{subtitle}</p>
          <div className="mt-8">{children}</div>
          <div className="mt-6 text-sm text-slate-400">{footer}</div>
        </div>
      </div>
    </div>
  );
}
