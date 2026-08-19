import Link from "next/link";
import { ArrowRight, FileUp, MessagesSquare, Network } from "lucide-react";

export default function Home() {
  return (
    <div className="space-y-8">
      <section className="rounded-3xl border bg-[linear-gradient(135deg,_oklch(0.95_0.04_165)_0%,_oklch(0.99_0.01_250)_55%,_oklch(0.96_0.03_120)_100%)] p-6 shadow-sm md:p-10">
        <p className="text-xs uppercase tracking-[0.22em] text-muted-foreground">Phase 8</p>
        <h1 className="mt-2 text-4xl font-semibold tracking-tight md:text-5xl">Frontend Wrapper</h1>
        <p className="mt-4 max-w-2xl text-lg text-muted-foreground">
          The UI now wraps ARIA APIs for ingestion management, streaming chat with tool events,
          graph exploration, and citation traceability.
        </p>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        <Link
          href="/documents"
          className="group rounded-2xl border bg-card/90 p-5 transition-transform hover:-translate-y-0.5"
        >
          <FileUp className="mb-4 size-6 text-primary" />
          <h2 className="text-xl font-semibold">Documents</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Drag-and-drop uploader, ingestion status, and document management library.
          </p>
          <p className="mt-4 inline-flex items-center gap-2 text-sm font-medium text-primary">
            Open uploader <ArrowRight className="size-4" />
          </p>
        </Link>

        <Link
          href="/chat"
          className="group rounded-2xl border bg-card/90 p-5 transition-transform hover:-translate-y-0.5"
        >
          <MessagesSquare className="mb-4 size-6 text-primary" />
          <h2 className="text-xl font-semibold">Streaming Chat</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            SSE-based assistant timeline with inline tool-call steps and citation source panel.
          </p>
          <p className="mt-4 inline-flex items-center gap-2 text-sm font-medium text-primary">
            Open chat <ArrowRight className="size-4" />
          </p>
        </Link>

        <Link
          href="/graph"
          className="group rounded-2xl border bg-card/90 p-5 transition-transform hover:-translate-y-0.5"
        >
          <Network className="mb-4 size-6 text-primary" />
          <h2 className="text-xl font-semibold">Knowledge Graph</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Explore entities and relationships with an interactive React Flow canvas.
          </p>
          <p className="mt-4 inline-flex items-center gap-2 text-sm font-medium text-primary">
            Open graph <ArrowRight className="size-4" />
          </p>
        </Link>
      </section>
    </div>
  );
}
