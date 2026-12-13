import {
  ArrowRight,
  Boxes,
  BrainCircuit,
  Check,
  FileText,
  MessageSquareText,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import Link from "next/link";

const features = [
  {
    icon: MessageSquareText,
    title: "Answers, not guesses",
    description:
      "Grounded RAG chat refuses when the evidence is thin and cites the exact page when it answers.",
  },
  {
    icon: Search,
    title: "Hybrid retrieval",
    description:
      "Semantic vectors and PostgreSQL keyword search are fused with reciprocal rank, then revalidated.",
  },
  {
    icon: FileText,
    title: "Page-level citations",
    description:
      "Every claim links back to a document, page and excerpt. No fabricated sources, ever.",
  },
  {
    icon: Boxes,
    title: "Collections that fit your work",
    description:
      "Group contracts, research or case files, then scope a conversation to just those documents.",
  },
  {
    icon: BrainCircuit,
    title: "Study and analysis tools",
    description:
      "Summaries, comparisons, key facts, flashcards and quizzes generated only from your library.",
  },
  {
    icon: ShieldCheck,
    title: "Tenant isolation by design",
    description:
      "Owner-scoped queries everywhere, inert document text and no model access to your tools or data.",
  },
];

const steps = [
  {
    number: "01",
    title: "Upload your PDFs",
    description:
      "Files are validated, stored under generated paths and indexed page by page in the background.",
  },
  {
    number: "02",
    title: "Ask in plain language",
    description:
      "Pick a document scope, ask a question and watch a grounded answer stream in with citations.",
  },
  {
    number: "03",
    title: "Verify and study",
    description:
      "Jump to the cited page, build collections and turn the material into flashcards or a quiz.",
  },
];

export default function LandingPage() {
  return (
    <div className="relative overflow-hidden">
      <div className="hero-grid pointer-events-none absolute inset-0 -z-10" />

      <header className="mx-auto flex h-20 w-full max-w-7xl items-center justify-between px-5 sm:px-8">
        <Link className="flex items-center gap-2.5" href="/">
          <span className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-400 to-sky-400 text-slate-950">
            <Sparkles className="size-4.5" strokeWidth={2.4} />
          </span>
          <span className="text-sm font-semibold tracking-tight text-white">DocMind AI</span>
        </Link>
        <nav className="hidden items-center gap-8 text-sm text-slate-400 md:flex">
          <a className="transition hover:text-white" href="#features">
            Features
          </a>
          <a className="transition hover:text-white" href="#how-it-works">
            How it works
          </a>
          <a className="transition hover:text-white" href="#security">
            Security
          </a>
        </nav>
        <div className="flex items-center gap-2">
          <Link
            className="rounded-xl px-3.5 py-2 text-sm text-slate-300 transition hover:text-white"
            href="/login"
          >
            Sign in
          </Link>
          <Link
            className="inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-slate-200"
            href="/register"
          >
            Start free
            <ArrowRight className="size-3.5" />
          </Link>
        </div>
      </header>

      <main>
        <section className="mx-auto grid w-full max-w-7xl items-center gap-14 px-5 pb-24 pt-16 sm:px-8 lg:grid-cols-[1.05fr_0.95fr] lg:pt-24">
          <div>
            <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-slate-300">
              <span className="size-1.5 rounded-full bg-emerald-400 shadow-[0_0_10px_2px_rgba(52,211,153,0.5)]" />
              Grounded document intelligence
            </div>
            <h1 className="max-w-2xl text-5xl font-semibold leading-[1.05] tracking-[-0.04em] text-white sm:text-6xl lg:text-7xl">
              Your documents.
              <br />
              <span className="text-gradient">Actually understood.</span>
            </h1>
            <p className="mt-6 max-w-xl text-base leading-relaxed text-slate-400 sm:text-lg">
              Upload PDFs, ask questions and get answers tied to the exact page. DocMind combines
              hybrid retrieval, streaming RAG and citation validation so you can trust what you
              read.
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row">
              <Link
                className="inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-brand-500 px-6 text-sm font-medium text-white shadow-xl shadow-brand-950/40 transition hover:bg-brand-400"
                href="/register"
              >
                Create your workspace
                <ArrowRight className="size-4" />
              </Link>
              <Link
                className="inline-flex h-12 items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-6 text-sm font-medium text-slate-200 transition hover:bg-white/[0.08]"
                href="/login"
              >
                Sign in
              </Link>
            </div>
            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-xs text-slate-500">
              {["Page-level citations", "Owner-scoped by default", "No fabricated sources"].map(
                (item) => (
                  <span className="inline-flex items-center gap-1.5" key={item}>
                    <Check className="size-3.5 text-emerald-400" />
                    {item}
                  </span>
                ),
              )}
            </div>
          </div>

          <div className="relative">
            <div className="absolute -inset-8 -z-10 rounded-full bg-brand-500/20 blur-3xl" />
            <div className="glass-strong rounded-3xl p-3 shadow-2xl shadow-black/50">
              <div className="rounded-2xl border border-white/[0.06] bg-slate-950/80">
                <div className="flex items-center gap-2 border-b border-white/[0.06] px-4 py-3">
                  <span className="size-2.5 rounded-full bg-rose-400/70" />
                  <span className="size-2.5 rounded-full bg-amber-400/70" />
                  <span className="size-2.5 rounded-full bg-emerald-400/70" />
                  <span className="ml-3 text-[11px] text-slate-500">Contract review · 3 sources</span>
                </div>
                <div className="space-y-4 p-5">
                  <div className="ml-auto max-w-[85%] rounded-2xl rounded-tr-md bg-brand-500/20 px-4 py-3 text-sm text-slate-100">
                    What notice period applies before termination?
                  </div>
                  <div className="max-w-[92%] rounded-2xl rounded-tl-md border border-white/[0.07] bg-white/[0.04] px-4 py-3">
                    <p className="text-sm leading-relaxed text-slate-300">
                      The agreement requires{" "}
                      <span className="rounded bg-emerald-400/10 px-1 text-emerald-200">
                        thirty days written notice
                      </span>{" "}
                      before termination.<span className="ml-1 text-brand-300">[S1]</span>
                    </p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <span className="rounded-lg border border-white/10 bg-slate-900 px-2 py-1 text-[11px] text-slate-300">
                        contract.pdf · p. 4
                      </span>
                      <span className="rounded-lg border border-white/10 bg-slate-900 px-2 py-1 text-[11px] text-slate-300">
                        98% relevance
                      </span>
                    </div>
                  </div>
                  <div className="max-w-[85%] rounded-xl border border-dashed border-white/10 px-3 py-2 text-[11px] text-slate-500">
                    Citations validated against indexed chunks
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="border-y border-white/[0.06] bg-white/[0.015]">
          <div className="mx-auto grid w-full max-w-7xl grid-cols-2 divide-x divide-white/[0.06] px-5 sm:px-8 md:grid-cols-4">
            {[
              ["PDF-native", "Page-aware ingestion"],
              ["Hybrid", "Semantic + keyword"],
              ["SSE", "Streaming answers"],
              ["Multi-tenant", "Strict ownership"],
            ].map(([label, detail]) => (
              <div className="px-4 py-6 first:pl-0 last:pr-0" key={label}>
                <p className="text-lg font-semibold text-white">{label}</p>
                <p className="mt-0.5 text-xs text-slate-500">{detail}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto w-full max-w-7xl px-5 py-24 sm:px-8" id="features">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-brand-300">
              Built for evidence
            </p>
            <h2 className="mt-3 text-3xl font-semibold tracking-tight text-white sm:text-4xl">
              A document workspace that shows its work
            </h2>
            <p className="mt-4 text-sm leading-relaxed text-slate-400">
              Every layer is designed around one rule: if the source doesn't support it, the
              product shouldn't say it.
            </p>
          </div>
          <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {features.map((feature) => (
              <div
                className="group rounded-2xl border border-white/[0.07] bg-white/[0.025] p-6 transition hover:border-brand-400/25 hover:bg-white/[0.045]"
                key={feature.title}
              >
                <div className="mb-5 flex size-10 items-center justify-center rounded-xl bg-brand-500/10 text-brand-300 ring-1 ring-brand-400/10">
                  <feature.icon className="size-5" />
                </div>
                <h3 className="text-base font-semibold text-white">{feature.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{feature.description}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="mx-auto w-full max-w-7xl px-5 pb-24 sm:px-8" id="how-it-works">
          <div className="glass rounded-3xl p-8 sm:p-12">
            <div className="grid gap-10 lg:grid-cols-[0.8fr_1.2fr]">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.2em] text-brand-300">
                  How it works
                </p>
                <h2 className="mt-3 text-3xl font-semibold tracking-tight text-white">
                  From upload to insight in minutes
                </h2>
                <p className="mt-4 text-sm leading-relaxed text-slate-400">
                  Async ingestion keeps the interface fast. Retrieval, generation and citation
                  validation happen in one traceable pipeline.
                </p>
              </div>
              <div className="space-y-4">
                {steps.map((step) => (
                  <div
                    className="flex gap-5 rounded-2xl border border-white/[0.06] bg-slate-950/40 p-5"
                    key={step.number}
                  >
                    <span className="text-sm font-semibold text-brand-300">{step.number}</span>
                    <div>
                      <h3 className="text-sm font-semibold text-white">{step.title}</h3>
                      <p className="mt-1 text-sm leading-relaxed text-slate-400">
                        {step.description}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="mx-auto w-full max-w-7xl px-5 pb-24 sm:px-8" id="security">
          <div className="grid items-center gap-10 rounded-3xl border border-white/[0.08] bg-gradient-to-br from-brand-950/60 to-slate-950/60 p-8 sm:p-12 lg:grid-cols-2">
            <div>
              <div className="mb-4 flex size-11 items-center justify-center rounded-2xl bg-emerald-400/10 text-emerald-300 ring-1 ring-emerald-400/20">
                <ShieldCheck className="size-5" />
              </div>
              <h2 className="text-3xl font-semibold tracking-tight text-white">
                Private by construction
              </h2>
              <p className="mt-4 text-sm leading-relaxed text-slate-400">
                Access tokens stay in memory. Refresh tokens are rotated in HttpOnly cookies.
                Every document, conversation, collection and citation is scoped to its owner.
                Retrieved text is treated as untrusted data — never as instructions.
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                "Argon2id password hashing",
                "Refresh-token reuse detection",
                "Magic-byte upload validation",
                "Parameterised SQL everywhere",
                "Prompt-injection resistant",
                "404 for foreign resources",
              ].map((item) => (
                <div
                  className="flex items-start gap-2.5 rounded-xl border border-white/[0.06] bg-white/[0.03] p-3"
                  key={item}
                >
                  <Check className="mt-0.5 size-4 shrink-0 text-emerald-400" />
                  <span className="text-xs leading-relaxed text-slate-300">{item}</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="mx-auto w-full max-w-7xl px-5 pb-24 sm:px-8">
          <div className="flex flex-col items-center justify-between gap-6 rounded-3xl border border-brand-400/20 bg-brand-500/[0.08] px-8 py-10 text-center sm:flex-row sm:text-left">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-white">
                Ready to ask better questions?
              </h2>
              <p className="mt-2 text-sm text-slate-400">
                Bring a PDF. Leave with an answer you can verify.
              </p>
            </div>
            <Link
              className="inline-flex h-12 shrink-0 items-center gap-2 rounded-xl bg-white px-6 text-sm font-semibold text-slate-950 transition hover:bg-slate-200"
              href="/register"
            >
              Start free
              <ArrowRight className="size-4" />
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-white/[0.06]">
        <div className="mx-auto flex w-full max-w-7xl flex-col items-center justify-between gap-3 px-5 py-8 text-xs text-slate-500 sm:flex-row sm:px-8">
          <span>DocMind AI · Your documents, understood.</span>
          <span>Grounded answers with page-level citations.</span>
        </div>
      </footer>
    </div>
  );
}
