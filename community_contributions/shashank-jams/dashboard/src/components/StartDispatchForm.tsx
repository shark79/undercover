import { useState } from "react";
import { startDispatch } from "../api";
import { ErrorMessage } from "./ErrorMessage";

export function StartDispatchForm({
  onStarted,
}: Readonly<{ onStarted: () => void }>) {
  const [atOnce, setAtOnce] = useState("3");
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);

  function submit(event: React.SyntheticEvent) {
    event.preventDefault();
    setError(undefined);
    setSending(true);
    startDispatch(Number(atOnce))
      .then(onStarted)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        setSending(false);
      });
  }

  return (
    <form className="start-dispatch" onSubmit={submit} noValidate>
      <label>
        <span>At once</span>
        <input
          className="mono"
          type="number"
          value={atOnce}
          onChange={(e) => {
            setAtOnce(e.target.value);
          }}
        />
      </label>
      <button className="primary" type="submit" disabled={sending}>
        Start dispatch
      </button>
      {error && <ErrorMessage message={error} />}
    </form>
  );
}
