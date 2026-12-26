declare global {
  interface Window {
    sa_event?: (
      eventName: string,
      metadata?: Record<string, string | number | boolean>,
    ) => void;
  }
}

export function trackEvent(
  eventName: string,
  metadata?: Record<string, string | number | boolean>,
): void {
  try {
    if (typeof window === "undefined" || typeof window.sa_event !== "function") {
      return;
    }
    if (metadata) {
      window.sa_event(eventName, metadata);
    } else {
      window.sa_event(eventName);
    }
  } catch {
    // Ignore analytics errors so user actions never fail.
  }
}
