"use client";

import { ArrowLeft } from "lucide-react";
import { CuratorMark } from "@/components/brand-icons";
import Link from "next/link";
import { AuthButtons } from "@/components/auth-buttons";
import { BRAND_NAME } from "@/lib/brand";

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[var(--canvas)] px-5 py-12 text-zinc-100">
      <div className="w-full max-w-[410px]">
        <Link
          href="/"
          className="focus-ring mb-8 inline-flex items-center gap-2 text-xs text-zinc-500 transition hover:text-zinc-200"
        >
          <ArrowLeft size={14} /> Back home
        </Link>
        <section className="studio-panel p-7 text-center sm:p-9">
          <CuratorMark size={44} className="mx-auto mb-5 text-cyan-300" />
          <h1 className="font-serif text-[34px] leading-tight">Sign in to {BRAND_NAME}</h1>
          <p className="studio-description mb-7">
            Save AI research papers and projects, and keep your research credits in sync
            across devices.
          </p>
          <AuthButtons />
          <Link className="mt-7 inline-block text-sm text-cyan-300 hover:underline" href="/discover">
            Browse papers as a guest
          </Link>
        </section>
      </div>
    </main>
  );
}
