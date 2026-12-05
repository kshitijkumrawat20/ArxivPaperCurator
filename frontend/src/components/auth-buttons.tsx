"use client";

import { SignInButton, SignUpButton } from "@clerk/nextjs";

export function AuthButtons({ compact = false }: Readonly<{ compact?: boolean }>) {
  const buttonSize = compact ? "px-4 py-3 text-xs" : "px-5 py-3.5 text-sm";

  return (
    <div className="space-y-2.5">
      <SignInButton mode="modal" fallbackRedirectUrl="/discover">
        <button
          type="button"
          className={`focus-ring flex w-full items-center justify-center rounded-xl border border-zinc-700/80 bg-zinc-100 font-medium text-zinc-950 transition hover:bg-white ${buttonSize}`}
        >
          Sign in
        </button>
      </SignInButton>
      <SignUpButton mode="modal" fallbackRedirectUrl="/discover">
        <button
          type="button"
          className={`focus-ring flex w-full items-center justify-center rounded-xl border border-zinc-800 bg-zinc-900/70 font-medium text-zinc-200 transition hover:border-zinc-700 hover:bg-zinc-900 ${buttonSize}`}
        >
          Create account
        </button>
      </SignUpButton>
    </div>
  );
}
