import { useEffect } from "react";

export const POLL_MS = 2000;

// Calls `refresh` every POLL_MS while `active`.
export function usePoll(refresh: () => unknown, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      void refresh();
    }, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [active, refresh]);
}
