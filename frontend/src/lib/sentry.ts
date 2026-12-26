import type { ErrorEvent } from "@sentry/nextjs";

const SENSITIVE_HEADERS = new Set([
  "authorization",
  "cookie",
  "set-cookie",
  "webhook-signature",
  "x-api-key",
  "x-clerk-auth-token",
  "proxy-authorization",
]);

export function getSentryDsn(): string {
  return (process.env.NEXT_PUBLIC_SENTRY_DSN ?? "").trim();
}

export function getSentryEnvironment(): string {
  return (
    process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT?.trim() ||
    process.env.NODE_ENV ||
    "production"
  );
}

export function scrubSentryEvent(event: ErrorEvent): ErrorEvent | null {
  if (event.request?.headers) {
    for (const header of Object.keys(event.request.headers)) {
      if (SENSITIVE_HEADERS.has(header.toLowerCase())) {
        delete event.request.headers[header];
      }
    }
  }
  if (event.request && "cookies" in event.request) {
    delete event.request.cookies;
  }
  if (event.user) {
    event.user = event.user.id ? { id: String(event.user.id) } : undefined;
  }
  return event;
}
