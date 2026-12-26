import * as Sentry from "@sentry/nextjs";
import { getSentryDsn, getSentryEnvironment, scrubSentryEvent } from "./src/lib/sentry";

const dsn = getSentryDsn();

if (dsn) {
  Sentry.init({
    dsn,
    environment: getSentryEnvironment(),
    tracesSampleRate: 0.1,
    beforeSend: scrubSentryEvent,
  });
}
