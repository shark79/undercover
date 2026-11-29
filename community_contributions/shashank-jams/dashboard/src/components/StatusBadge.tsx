import { decisionLabels, statusLabels } from "../format";
import type { Decision, Status } from "../types";

export function StatusBadge({ status }: Readonly<{ status: Status }>) {
  return (
    <span className={`badge status-${status}`}>{statusLabels[status]}</span>
  );
}

export function DecisionBadge({ decision }: Readonly<{ decision: Decision }>) {
  return (
    <span className={`badge ${decision}`}>{decisionLabels[decision]}</span>
  );
}
