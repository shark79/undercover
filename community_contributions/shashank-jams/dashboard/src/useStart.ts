import { useState } from "react";

// Runs a start request; `error` holds the backend's refusal until the next try.
export function useStart(start: () => Promise<unknown>, onStarted: () => void) {
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);

  function submit(event: React.SyntheticEvent) {
    event.preventDefault();
    setError(undefined);
    setSending(true);
    start()
      .then(onStarted)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        setSending(false);
      });
  }
  return { error, sending, submit };
}
