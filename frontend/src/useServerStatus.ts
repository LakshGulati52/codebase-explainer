import { useEffect, useState } from "react";

export type ServerStatus = "checking" | "waking" | "ready";

const RETRY_MS = 3000;

/** Polls until the backend answers. Free hosting sleeps when idle, so a slow start is normal. */
export function useServerStatus(): ServerStatus {
  const [status, setStatus] = useState<ServerStatus>("checking");

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;

    async function check() {
      try {
        const response = await fetch("/api/health/ready", { signal: controller.signal });
        if (response.ok) {
          setStatus("ready");
          return;
        }
      } catch {
        // Not reachable yet: fall through and retry.
      }
      if (controller.signal.aborted) return;
      setStatus("waking");
      timer = window.setTimeout(check, RETRY_MS);
    }

    // A sleeping server holds the first request open instead of failing it.
    const slow = window.setTimeout(
      () => setStatus((current) => (current === "checking" ? "waking" : current)),
      RETRY_MS,
    );
    void check();

    return () => {
      controller.abort();
      window.clearTimeout(timer);
      window.clearTimeout(slow);
    };
  }, []);

  return status;
}
