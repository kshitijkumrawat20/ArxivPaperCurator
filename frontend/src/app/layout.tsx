import type { Metadata } from "next";
import Script from "next/script";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "katex/dist/katex.min.css";
import { ClerkProvider } from "@clerk/nextjs";
import { AuthProvider } from "@/components/auth-provider";
import { AppShell } from "@/components/app-shell";
import { BRAND_DOMAIN, BRAND_NAME, BRAND_TAGLINE } from "@/lib/brand";
import "./globals.css";
import "./journal.css";

export const metadata: Metadata = {
  metadataBase: new URL(BRAND_DOMAIN),
  title: {
    default: BRAND_NAME,
    template: `%s | ${BRAND_NAME}`,
  },
  description: BRAND_TAGLINE,
  openGraph: {
    type: "website",
    siteName: BRAND_NAME,
    title: BRAND_NAME,
    description: BRAND_TAGLINE,
    url: BRAND_DOMAIN,
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const simpleAnalyticsEnabled =
    process.env.NEXT_PUBLIC_SIMPLE_ANALYTICS_ENABLED === "true";

  return (
    <html lang="en">
      <body>
        <ClerkProvider>
          <AuthProvider>
            <AppShell>{children}</AppShell>
          </AuthProvider>
        </ClerkProvider>
        {simpleAnalyticsEnabled && (
          <>
            <Script
              src="https://scripts.simpleanalyticscdn.com/latest.js"
              strategy="afterInteractive"
            />
            <noscript>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="https://queue.simpleanalyticscdn.com/noscript.gif"
                alt=""
                referrerPolicy="no-referrer-when-downgrade"
              />
            </noscript>
          </>
        )}
      </body>
    </html>
  );
}
