import type { Metadata } from "next";
import Link from "next/link";
import { BRAND_NAME, SUPPORT_EMAIL } from "@/lib/brand";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description: `Privacy Policy for ${BRAND_NAME}, detailing account, workspace, payment processing, and data deletion practices.`,
};

export default function PrivacyPage() {
  return (
    <article className="studio-page max-w-4xl space-y-6">
      <header className="border-b border-zinc-800 pb-6">
        <p className="studio-kicker">Legal</p>
        <h1 className="studio-title">Privacy Policy</h1>
        <p className="studio-description">
          How {BRAND_NAME} collects, processes, and protects your information.
        </p>
        <p className="mt-3 font-mono text-xs text-zinc-500">
          Last updated: December 26, 2026
        </p>
      </header>

      <div className="studio-panel space-y-7 p-6 sm:p-8 text-sm leading-relaxed text-zinc-300">
        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">1. Information We Collect</h2>
          <ul className="list-disc space-y-1.5 pl-5 text-zinc-400">
            <li>
              <strong className="font-medium text-zinc-200">Account information:</strong> When you create an account or
              sign in via Clerk, we receive your Clerk user ID, email address, and profile name if provided.
            </li>
            <li>
              <strong className="font-medium text-zinc-200">Workspace activity:</strong> Saved papers, saved project
              descriptions, paper upvotes, Copilot and paper-scoped questions, and your credit balance and transaction
              ledger entries.
            </li>
            <li>
              <strong className="font-medium text-zinc-200">Technical &amp; security logs:</strong> Basic request
              metadata (such as IP-based rate-limit counters, timestamps, and error diagnostics) required to keep the API
              secure and reliable.
            </li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">2. Payment Data</h2>
          <p className="text-zinc-400">
            All checkout transactions, credit/debit card details, UPI information, and billing addresses are collected
            and processed directly by <strong className="font-medium text-zinc-200">Dodo Payments</strong>, our Merchant
            of Record. {BRAND_NAME} never receives or stores raw card numbers, CVVs, or bank account credentials; we
            only store checkout session references, pack IDs, payment statuses, and credit ledger entries.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">3. Third-Party Service Providers</h2>
          <p className="text-zinc-400">
            {BRAND_NAME} relies on the following infrastructure and service partners strictly to operate the platform:
          </p>
          <ul className="list-disc space-y-1.5 pl-5 text-zinc-400">
            <li><strong className="font-medium text-zinc-200">Clerk:</strong> User authentication and session management.</li>
            <li><strong className="font-medium text-zinc-200">Dodo Payments:</strong> Payment processing, invoicing, and tax compliance.</li>
            <li><strong className="font-medium text-zinc-200">Vercel:</strong> Web frontend hosting and delivery.</li>
            <li><strong className="font-medium text-zinc-200">AWS / Amazon Bedrock:</strong> Backend infrastructure and AI model inference.</li>
            <li><strong className="font-medium text-zinc-200">Jina AI:</strong> Query and passage embeddings for hybrid semantic retrieval.</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">4. Data Usage &amp; Retention</h2>
          <p className="text-zinc-400">
            We use your data strictly to authenticate your workspace, sync saved papers and projects, process credit
            purchases, prevent abuse, and generate requested research answers. We do{" "}
            <strong className="font-medium text-zinc-200">not</strong> sell, rent, or trade your personal data to third
            parties. Account and credit ledger records are retained while your account remains active or as required for
            financial accounting and fraud prevention.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">5. Your Rights &amp; Data Deletion</h2>
          <p className="text-zinc-400">
            You may request access to, correction of, or deletion of your {BRAND_NAME} account and associated personal
            workspace data at any time by emailing{" "}
            <a href={`mailto:${SUPPORT_EMAIL}`} className="text-cyan-300 hover:underline">
              {SUPPORT_EMAIL}
            </a>{" "}
            from your registered account email. For billing inquiries or support, you can also visit our{" "}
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
