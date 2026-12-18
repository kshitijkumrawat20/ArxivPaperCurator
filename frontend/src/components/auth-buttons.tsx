"use client";

import { SignInButton, SignUpButton } from "@clerk/nextjs";

export function AuthButtons({ compact = false }: Readonly<{ compact?: boolean }>) {
  const buttonSize = compact ? "min-h-10" : "min-h-11";

  return (
    <div className="space-y-2.5">
      <SignInButton mode="modal" fallbackRedirectUrl="/discover">
        <button
          type="button"
          className={`studio-button w-full ${buttonSize}`}
        >
          Sign in
        </button>
      </SignInButton>
      <SignUpButton mode="modal" fallbackRedirectUrl="/discover">
        <button
          type="button"
          className={`studio-button secondary w-full ${buttonSize}`}
        >
          Create account
        </button>
      </SignUpButton>
    </div>
  );
}
