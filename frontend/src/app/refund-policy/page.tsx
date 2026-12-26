import type { Metadata } from "next";
import Link from "next/link";
import { BRAND_NAME, SUPPORT_EMAIL } from "@/lib/brand";

export const metadata: Metadata = {
  title: "Refund & Cancellation Policy",
  description: `Refund and cancellation policy for ${BRAND_NAME} one-time prepaid digital credit packs.`,
};

export default function RefundPolicyPage() {
  return (
    <article className="studio-page max-w-4xl space-y-6">
      <header className="border-b border-zinc-800 pb-6">
        <p className="studio-kicker">Billing &amp; Legal</p>
        <h1 className="studio-title">Refund &amp; Cancellation Policy</h1>
        <p className="studio-description">
          Clear rules for prepaid digital credit pack refunds on {BRAND_NAME}.
        </p>
        <p className="mt-3 font-mono text-xs text-zinc-500">
          Last updated: December 26, 2026
        </p>
      </header>

      <div className="studio-panel space-y-7 p-6 sm:p-8 text-sm leading-relaxed text-zinc-300">
        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">1. One-Time Digital Credit Packs</h2>
          <p className="text-zinc-400">
            {BRAND_NAME} sells one-time prepaid digital credit packs (Starter Pack and Researcher Pack) with no
            recurring subscriptions, auto-renewals, or cancellation fees. Credits purchased in a pack never expire.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">2. Refund Eligibility</h2>
          <ul className="list-disc space-y-2 pl-5 text-zinc-400">
            <li>
              <strong className="font-medium text-zinc-200">Unused packs within 7 days:</strong> You are eligible for a
              full refund within <strong className="font-medium text-zinc-200">7 days of purchase</strong> if the
              purchased credit pack is <strong className="font-medium text-zinc-200">completely unused</strong> (0
              credits consumed from that pack).
            </li>
            <li>
              <strong className="font-medium text-zinc-200">Billing errors &amp; technical failures:</strong> We provide
              a full refund or credit balance correction for verified duplicate charges, unauthorized billing errors, or
              confirmed technical failures where credits were not delivered after a successful payment.
            </li>
            <li>
              <strong className="font-medium text-zinc-200">Used or partially used packs:</strong> Once any credits from
              a purchased pack have been spent on AI compute queries (Copilot, Ask this paper, or Deep Dive), the pack
              is considered consumed and is non-refundable, except where required by applicable law or for verified
              billing errors.
            </li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">3. How to Request a Refund</h2>
          <p className="text-zinc-400">
            To request a refund, email{" "}
            <a href={`mailto:${SUPPORT_EMAIL}`} className="text-cyan-300 hover:underline">
              {SUPPORT_EMAIL}
            </a>{" "}
            with your registered account email address and your Dodo Payments order or payment ID (found on your
            receipt). Approved refunds are issued back to your original payment method via{" "}
            <strong className="font-medium text-zinc-200">Dodo Payments</strong> within{" "}
            <strong className="font-medium text-zinc-200">5–10 business days</strong>.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="font-serif text-2xl text-zinc-100">4. Credit Balance Adjustment on Refund</h2>
          <p className="text-zinc-400">
            When a refund is processed, the corresponding credited balance from the refunded pack is automatically
            deducted from your {BRAND_NAME} account credit ledger. View current packs on{" "}
            <Link href="/pricing" className="text-cyan-300 hover:underline">
              Pricing
            </Link>{" "}
            or reach out via our{" "}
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
