import type { Decision, LabelledSet, RunStatus, Status } from "./types";

export const statusLabels: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  waiting_for_sign_off: "Waiting for sign-off",
  decided: "Decided",
  left_for_recruiter: "Left for a recruiter",
};

export const decisionLabels: Record<Decision, string> = {
  approve: "Approve",
  hold: "Hold",
  reject: "Reject",
};

export const formatCost = (cost: number) => `$${cost.toFixed(4)}`;

export const formatSeconds = (seconds: number | null) =>
  `${(seconds ?? 0).toFixed(1)} s`;

export const formatScore = (score: number) => score.toFixed(1);

export function formatTime(iso: string) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? iso
    : date.toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });
}

export const knockoutNames: Record<string, string> = {
  K1: "Professional software engineering",
  K2: "AI or ML in production",
  K3: "A programming language",
  K4: "Work authorization",
};

export const criterionNames: Record<string, string> = {
  C1: "Production AI and LLM applications",
  C2: "Agents and retrieval",
  C3: "Evaluation, observability and guardrails",
  C4: "Backend APIs and distributed systems",
  C5: "Deployment and MLOps",
  C6: "Enterprise integration, cloud and data",
  C7: "Delivery with stakeholders",
  C8: "AI coding tools and reusable assets",
};

export function safeUrl(url: string) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:"
      ? parsed.href
      : undefined;
  } catch {
    return undefined;
  }
}

export const runStatusLabels: Record<RunStatus, string> = {
  running: "Running",
  finished: "Finished",
  stopped: "Stopped",
};

// "rubric-3: Knock-outs" becomes "Rubric 3. Knock-outs".
export function formatSection(detail: string) {
  const match = /^([a-z-]+)-(\d+): (.+)$/.exec(detail);
  if (!match) return detail;
  const name = match[1].replaceAll("-", " ");
  return `${name.charAt(0).toUpperCase()}${name.slice(1)} ${match[2]}. ${match[3]}`;
}

export const formatPercent = (share: number) => `${(share * 100).toFixed(1)}%`;

export const formatMoney = (amount: number) =>
  amount.toLocaleString("en-US", { style: "currency", currency: "USD" });

export const formatOptionalSeconds = (seconds: number | null) =>
  seconds === null ? "None" : formatSeconds(seconds);

export const setLabels: Record<LabelledSet, string> = {
  evaluation: "Evaluation set",
  held_out: "Held-out set",
};

export const missLabels: Record<string, string> = {
  "no screen": "No screen",
  decision: "Decision",
  knockouts: "Knock-outs",
  critical: "Critical ratings",
  score_band: "Score band",
};
