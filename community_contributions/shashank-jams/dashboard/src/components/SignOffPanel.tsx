import { useState } from "react";
import { listRecruiters, signOff } from "../api";
import { useLoad } from "../useLoad";
import type { Application } from "../types";
import { ErrorMessage } from "./ErrorMessage";

export function SignOffPanel({
  application,
  onChange,
}: Readonly<{
  application: Application;
  onChange: (application: Application) => void;
}>) {
  const recruiters = useLoad(listRecruiters, "recruiters");
  const [chosen, setChosen] = useState("");
  const [error, setError] = useState<string>();

  function submit(event: React.SyntheticEvent) {
    event.preventDefault();
    setError(undefined);
    signOff(application.application_id, chosen)
      .then(onChange)
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : String(e));
      });
  }

  return (
    <form className="panel" onSubmit={submit}>
      <fieldset>
        <legend>Sign off this rejection</legend>
        <p className="muted">
          The candidate isn't told until a recruiter signs off.
        </p>
        {recruiters.error && <ErrorMessage message={recruiters.error} />}
        {recruiters.data?.map((r) => (
          <label key={r.recruiter_id} className="choice">
            <input
              type="radio"
              name="recruiter"
              value={r.recruiter_id}
              disabled={!r.can_sign_off_rejections}
              checked={chosen === r.recruiter_id}
              onChange={() => {
                setChosen(r.recruiter_id);
              }}
            />
            <span>
              <span className="mono">{r.recruiter_id}</span> {r.name}, {r.role}
              {r.can_sign_off_rejections ? "" : " (can't sign off)"}
            </span>
          </label>
        ))}
      </fieldset>
      <button type="submit" className="primary" disabled={!chosen}>
        Sign off
      </button>
      {error && <ErrorMessage message={error} />}
    </form>
  );
}
