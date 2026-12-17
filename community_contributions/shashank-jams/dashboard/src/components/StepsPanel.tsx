import { formatSection, formatTime } from "../format";
import type { Step } from "../types";

const kindLabels: Record<Step["kind"], string> = {
  start: "Start",
  tool_call: "Tool call",
  tool_result: "Tool result",
  reply: "Reply",
  read: "Read",
  release: "Release",
  error: "Error",
  carry_on: "Carried on",
  parked: "Parked",
};

export function StepsPanel({ steps }: Readonly<{ steps: Step[] }>) {
  return (
    <section className="panel" aria-labelledby="steps-heading">
      <h2 id="steps-heading">Steps</h2>
      {steps.length === 0 ? (
        <p>No steps yet</p>
      ) : (
        <ol className="plain steps">
          {steps.map((s) => (
            <li key={s.step_id} className={`step ${s.kind}`}>
              <span className="step-meta">
                {kindLabels[s.kind]}, {formatTime(s.at)}
              </span>
              <pre className="mono step-detail">
                {s.kind === "read" ? formatSection(s.detail) : s.detail}
              </pre>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
