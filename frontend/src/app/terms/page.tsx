import type { Metadata } from "next";
import Link from "next/link";
import { ARXIV_DISCLAIMER, BRAND_NAME, SUPPORT_EMAIL } from "@/lib/brand";

export const metadata: Metadata = {
  title: "Terms of Service",
  description: `Terms of Service for ${BRAND_NAME}, governing workspace usage, prepaid AI credit packs, and Dodo Payments billing.`,
};

export default function TermsPage() {
  return (
    <article className="studio-page max-w-4xl space-y-6">
      <header className="border-b border-zinc-800 pb-6">
        <p className="studio-kicker">Legal</p>
        <h1 className="studio-title">Terms of Service</h1>
        <p className="studio-description">
          Effective terms governing your access to and use of {BRAND_NAME}.
        </p>
        <p className="mt-3 font-mono text-xs text-zinc-500">
          Last updated: December 26, 2026
        </p>
      </header>

      <div className="studio-panel space-y-7 p-6 sm:p-8 text-sm leading-relaxed text-zinc-300">
        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">1. Service Overview</h2>
          <p className="text-zinc-400">
            {BRAND_NAME} provides an AI research workspace for discovering AI research papers, reading parsed paper
            sections, comparing benchmark leaderboards, matching papers to engineering projects, and running
            credit-based AI workflows including the grounded RAG Copilot, Ask this paper, and structured Deep Dive
            briefs.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">2. Credits &amp; Billing</h2>
          <p className="text-zinc-400">
            New accounts receive 10 free starter credits upon signup. Optional one-time prepaid digital credit packs
            are available on our <Link href="/pricing" className="text-cyan-300 hover:underline">Pricing page</Link>:
            the <strong className="font-medium text-zinc-200">Starter Pack</strong> (150 credits for $9 USD) and the{" "}
            <strong className="font-medium text-zinc-200">Researcher Pack</strong> (400 credits for $19 USD).
          </p>
          <p className="text-zinc-400">
            Credits are consumed only when a credit-metered AI request succeeds (1 credit per Copilot answer, Ask this
            paper response, or Deep Dive brief). Purchased credits do not expire, carry no recurring subscription fee,
            have no cash value outside {BRAND_NAME}, and are non-transferable between accounts.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">3. Merchant of Record</h2>
          <p className="text-zinc-400">
            All payments, checkout sessions, invoicing, payment processing, and applicable sales taxes or VAT are handled
            by <strong className="font-medium text-zinc-200">Dodo Payments</strong> acting as our Merchant of Record.
            By completing a purchase, you also agree to applicable payment terms presented at checkout. Refunds are
            governed by our{" "}
            <Link href="/refund-policy" className="text-cyan-300 hover:underline">
              Refund &amp; Cancellation Policy
            </Link>
            .
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">4. AI Outputs &amp; No Warranty</h2>
          <p className="text-zinc-400">
            Answers, summaries, extracted benchmarks, and Deep Dive briefs on {BRAND_NAME} are AI-generated from
            indexed research papers for informational and research purposes only. While outputs are grounded in
            retrieved excerpts, AI models can make omissions or errors. Always verify critical claims, equations,
            metrics, and implementation details against the original source paper. {BRAND_NAME} is provided on an
            &ldquo;as is&rdquo; and &ldquo;as available&rdquo; basis without warranties of any kind.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">5. Acceptable Use</h2>
          <p className="text-zinc-400">
            You agree not to misuse {BRAND_NAME}. Prohibited conduct includes automated scraping or bulk harvesting of
            endpoints, attempting to bypass or abuse rate limits, sharing accounts or authentication tokens to
            circumvent credit controls, interfering with service infrastructure, or using the platform for unlawful
            activity. We reserve the right to suspend or terminate access that violates these terms.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">6. Intellectual Property &amp; arXiv Disclaimer</h2>
          <p className="text-zinc-400">
            Research paper PDFs, abstracts, metadata, and author content remain the intellectual property of their
            respective authors and licensors on arXiv. {ARXIV_DISCLAIMER} The {BRAND_NAME} interface, branding, and
            curated application workflows belong to {BRAND_NAME}.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">7. Governing Law &amp; Support</h2>
          <p className="text-zinc-400">
            These Terms of Service are governed by and construed in accordance with the laws of India, without regard to
            conflict-of-law principles. For questions about these terms or billing support, contact us at{" "}
            <a href={`mailto:${SUPPORT_EMAIL}`} className="text-cyan-300 hover:underline">
              {SUPPORT_EMAIL}
            </a>{" "}
            or visit our{" "}
            <Link href="/contact" className="text-cyan-300 hover:underline">
              Contact page
            </Link>
            .
          </p>
        </section>
      </div>
    </article>
  );
}
