import type { Metadata } from "next";
import { Mail, Clock, FileText, CreditCard } from "lucide-react";
import Link from "next/link";
import { ARXIV_DISCLAIMER, BRAND_NAME, BRAND_TAGLINE, SUPPORT_EMAIL } from "@/lib/brand";

export const metadata: Metadata = {
  title: "Contact & Support",
  description: `Contact ${BRAND_NAME} support for billing, refund requests, and technical paper workspace inquiries.`,
};

export default function ContactPage() {
  return (
    <article className="studio-page max-w-4xl space-y-6">
      <header className="border-b border-zinc-800 pb-6">
        <p className="studio-kicker">Support</p>
        <h1 className="studio-title">Contact &amp; Support</h1>
        <p className="studio-description">
          Get help with {BRAND_NAME} billing, credit packs, or technical paper indexing questions.
        </p>
        <p className="mt-3 font-mono text-xs text-zinc-500">
          Last updated: December 26, 2026
        </p>
      </header>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="studio-panel p-6 space-y-3">
          <div className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-cyan-300">
            <Mail size={14} /> Direct Support Email
          </div>
          <p className="text-lg font-medium text-zinc-100">
            <a href={`mailto:${SUPPORT_EMAIL}`} className="hover:text-cyan-300 hover:underline">
              {SUPPORT_EMAIL}
            </a>
          </p>
          <p className="flex items-center gap-2 text-xs text-zinc-400">
            <Clock size={13} className="shrink-0 text-zinc-500" />
            Expected response time: within 24–48 business hours.
          </p>
        </section>

        <section className="studio-panel p-6 space-y-3">
          <div className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-cyan-300">
            <FileText size={14} /> About {BRAND_NAME}
          </div>
          <p className="text-sm leading-relaxed text-zinc-400">
            {BRAND_TAGLINE}. Explore papers, read parsed sections, compare benchmark leaderboards, match projects, and
            run grounded RAG Q&amp;A.
          </p>
          <p className="text-xs text-zinc-500">{ARXIV_DISCLAIMER}</p>
        </section>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="studio-panel p-6 space-y-2">
          <h2 className="flex items-center gap-2 font-serif text-xl text-zinc-100">
            <CreditCard size={17} className="text-cyan-300" /> Billing &amp; Refund Inquiries
          </h2>
          <p className="text-sm leading-relaxed text-zinc-400">
            For checkout questions, missing credits, invoice help, or refund requests, please include:
          </p>
          <ul className="list-disc space-y-1 pl-5 text-sm text-zinc-400">
            <li>Your signed-in {BRAND_NAME} account email address</li>
            <li>Your Dodo Payments order or payment ID from your receipt</li>
            <li>A brief note on the issue or refund request</li>
          </ul>
        </section>

        <section className="studio-panel p-6 space-y-2">
          <h2 className="font-serif text-xl text-zinc-100">Technical &amp; Paper Issues</h2>
          <p className="text-sm leading-relaxed text-zinc-400">
            For PDF parsing errors, Copilot citations, or account deletion requests, please include:
          </p>
          <ul className="list-disc space-y-1 pl-5 text-sm text-zinc-400">
            <li>The arXiv paper ID (for example, <span className="font-mono text-zinc-300">1706.03762</span>)</li>
            <li>The page URL and the behavior you observed</li>
            <li>Your registered email if requesting account/data deletion</li>
          </ul>
        </section>
      </div>

      <section className="studio-panel flex flex-wrap items-center justify-between gap-4 p-5 text-sm">
        <span className="text-zinc-400">Quick links for billing &amp; policies:</span>
        <nav aria-label="Support and policy links" className="flex flex-wrap gap-4 text-cyan-300">
          <Link href="/pricing" className="hover:underline">Pricing</Link>
          <Link href="/refund-policy" className="hover:underline">Refund Policy</Link>
          <Link href="/terms" className="hover:underline">Terms of Service</Link>
          <Link href="/privacy" className="hover:underline">Privacy Policy</Link>
        </nav>
      </section>
    </article>
  );
}
