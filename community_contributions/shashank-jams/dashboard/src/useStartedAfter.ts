import { useEffect, useState } from "react";
import { POLL_MS } from "./usePoll";

const GIVE_UP_MS = 15 * POLL_MS;

// After an accepted start, `pending` is true until a run newer than the one
// shown then (`latestId`, undefined while loading) appears; after GIVE_UP_MS it
// gives up and `gaveUp` is true, so the page can say the run never appeared.
export function useStartedAfter(latestId: string | null | undefined) {
  const [after, setAfter] = useState<{ id: string | null }>();
  const [gaveUp, setGaveUp] = useState(false);
  const waiting =
    after !== undefined && latestId !== undefined && latestId === after.id;

  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => {
      setGaveUp(true);
    }, GIVE_UP_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [waiting, after]);

  return {
    pending: waiting && !gaveUp,
    gaveUp: waiting && gaveUp,
    markStarted: () => {
      setGaveUp(false);
      setAfter({ id: latestId ?? null });
    },
  };
}
