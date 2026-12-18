import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "katex/dist/katex.min.css";
import { ClerkProvider } from "@clerk/nextjs";
import { AuthProvider } from "@/components/auth-provider";
import { AppShell } from "@/components/app-shell";
import "./globals.css";
import "./journal.css";

export const metadata: Metadata = {
  title: "ArXiv Paper Curator",
  description: "Discover research and explore evidence-grounded paper insights.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>
        <ClerkProvider>
          <AuthProvider>
            <AppShell>{children}</AppShell>
          </AuthProvider>
        </ClerkProvider>
      </body>
    </html>
  );
}
