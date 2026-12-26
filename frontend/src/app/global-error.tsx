"use client";

import * as Sentry from "@sentry/nextjs";
import { useEffect } from "react";
import { BRAND_NAME } from "@/lib/brand";
import { getSentryDsn } from "@/lib/sentry";

export default function GlobalError({
  error,
  reset,
  retry,
}: {
  error: unknown;
  reset?: () => void;
  retry?: () => void;
}) {
  useEffect(() => {
    if (getSentryDsn()) {
      Sentry.captureException(error);
    }
  }, [error]);

  const handleRetry = retry ?? reset;

  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "grid",
          placeItems: "center",
          padding: "24px",
          background: "#121313",
          color: "#f3efe7",
          fontFamily:
            'Inter, "Segoe UI", ui-sans-serif, system-ui, sans-serif',
        }}
      >
        <main
          style={{
            width: "100%",
            maxWidth: "460px",
            background: "#1b1c1d",
            border: "1px solid #333536",
            borderRadius: "14px",
            padding: "28px",
          }}
        >
          <p
            style={{
              margin: "0 0 8px",
              fontSize: "11px",
              letterSpacing: "0.1em",
              textTransform: "uppercase",
              color: "#97c5fb",
              fontFamily: 'ui-monospace, "JetBrains Mono", monospace',
            }}
          >
            {BRAND_NAME}
          </p>
          <h1
            style={{
              margin: "0 0 10px",
              fontSize: "26px",
              fontWeight: 500,
              lineHeight: 1.2,
              fontFamily: "Georgia, serif",
            }}
          >
            Something went wrong
          </h1>
          <p
            style={{
              margin: "0 0 20px",
              fontSize: "14px",
              lineHeight: 1.6,
              color: "#b9b2a6",
            }}
          >
            An unexpected error interrupted this page. Try reloading the view or return to the catalog.
          </p>
          <div style={{ display: "flex", gap: "12px", flexWrap: "wrap" }}>
            {handleRetry && (
              <button
                type="button"
                onClick={() => handleRetry()}
                style={{
                  border: "none",
                  borderRadius: "9px",
                  padding: "10px 16px",
                  fontSize: "14px",
                  fontWeight: 550,
                  cursor: "pointer",
                  background: "#97c5fb",
                  color: "#121313",
                }}
              >
                Try again
              </button>
            )}
            <a
              href="/"
              style={{
                display: "inline-flex",
                alignItems: "center",
                borderRadius: "9px",
                border: "1px solid #333536",
                padding: "10px 16px",
                fontSize: "14px",
                fontWeight: 500,
                color: "#f3efe7",
                textDecoration: "none",
              }}
            >
              Back home
            </a>
          </div>
        </main>
      </body>
    </html>
  );
}
