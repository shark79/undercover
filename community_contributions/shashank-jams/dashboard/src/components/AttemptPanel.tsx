import type { Application, Step } from "../types";

// Where an unscreened application stands after a failed attempt.
export function AttemptPanel({
  application,
  steps,
}: Readonly<{ application: Application; steps: Step[] }>) {
  const lastError = steps.findLast((s) => s.kind === "error");
  let message = "Not screened yet";
  if (application.attempts > 0 && application.status === "waiting")
    message = `Back in the queue (attempt ${application.attempts.toString()} of ${application.max_attempts.toString()})`;
  if (application.status === "left_for_recruiter")
    message = `Left for a recruiter after ${application.max_attempts.toString()} failed attempts`;
  return (
    <section className="panel">
      <h2>Screen</h2>
      <p>{message}</p>
      {application.attempts > 0 && lastError && (
        <p className="last-error mono" data-testid="last-error">
          {lastError.detail}
        </p>
      )}
    </section>
  );
}
