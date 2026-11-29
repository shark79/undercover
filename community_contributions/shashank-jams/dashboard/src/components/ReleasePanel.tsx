import { useState } from "react";
import { release } from "../api";
import { formatTime } from "../format";
import type { Application } from "../types";
import { ErrorMessage } from "./ErrorMessage";

export function ReleasePanel({
  application,
  onChange,
}: Readonly<{
  application: Application;
  onChange: (application: Application) => void;
}>) {
  const [error, setError] = useState<string>();
  const decision = application.screen?.decision;
  if (application.status !== "decided" || !decision || decision === "hold")
    return null;

  if (application.released_at)
    return (
      <p className="panel">Released {formatTime(application.released_at)}</p>
    );

  function submit() {
    setError(undefined);
    release(application.application_id)
      .then(onChange)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : String(e));
      });
  }

  return (
    <div className="panel">
      <button type="button" className="primary" onClick={submit}>
        Release decision
      </button>
      {error && <ErrorMessage message={error} />}
    </div>
  );
}
