import { useState } from "react";
import { startDispatch } from "../api";
import { useStart } from "../useStart";
import { ErrorMessage } from "./ErrorMessage";

export function StartDispatchForm({
  onStarted,
}: Readonly<{ onStarted: () => void }>) {
  const [atOnce, setAtOnce] = useState("3");
  const { error, sending, submit } = useStart(
    () => startDispatch(Number(atOnce)),
    onStarted,
  );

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
