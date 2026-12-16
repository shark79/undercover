import { formatTime } from "../format";
import type { Application } from "../types";

export function ReleasePanel({
  application,
}: Readonly<{ application: Application }>) {
  const { released_at: released, sign_off: signOff } = application;
  const signed = signOff
    ? `Signed off by ${signOff.recruiter_id} ${signOff.name}, ${formatTime(signOff.at)}`
    : null;
  if (released)
    return (
      <div className="panel">
        <p>Released {formatTime(released)}</p>
        {signed && <p className="muted">{signed}</p>}
      </div>
    );
  if (signed)
    return <p className="panel">{signed}. The agent releases it next.</p>;
  return null;
}
