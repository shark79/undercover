import { vi } from "vitest";
import type {
  Application,
  Count,
  Evaluation,
  EvaluationRow,
  Measures,
  Run,
  Screen,
  Step,
  Summary,
} from "./types";

// Keys are "METHOD /path"; a function value gets the parsed request body.
// A Response value is returned as is, to simulate an error.
export function stubFetch(routes: Record<string, unknown>) {
  const fetchStub = vi.fn((url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url.replace("/api", "")}`;
    if (!(key in routes))
      return Promise.resolve(
        Response.json({ detail: `No route ${key}` }, { status: 404 }),
      );
    const route = routes[key];
    const body = init?.body
      ? (JSON.parse(init.body as string) as unknown)
      : null;
    const value =
      typeof route === "function"
        ? (route as (b: unknown) => unknown)(body)
        : route;
    return Promise.resolve(
      value instanceof Response ? value : Response.json(value),
    );
  });
  vi.stubGlobal("fetch", fetchStub);
  return fetchStub;
}

export const errorResponse = (status: number, detail: string) =>
  Response.json({ detail }, { status });

export const summary = (over: Partial<Summary> = {}): Summary => ({
  application_id: "APP-5001",
  submitted_on: "2026-03-02",
  status: "waiting",
  attempts: 0,
  run_id: null,
  thread_id: null,
  decision: null,
  score: null,
  ...over,
});

export const screen = (over: Partial<Screen> = {}): Screen => ({
  knockouts: { K1: "pass", K2: "pass", K3: "pass", K4: "pass" },
  ratings: Object.fromEntries(
    ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8"].map((id) => [
      id,
      { rating: 3, evidence: `Evidence for ${id}` },
    ]),
  ),
  hold_reasons: [],
  decision: "approve",
  reference: ["C1", "C3"],
  rationale: "The candidate meets the bar on C1 and C3.",
  score: 72.4,
  requires_sign_off: false,
  ...over,
});

export const count = (over: Partial<Count> = {}): Count => ({
  months: 38,
  shortest: 38,
  longest: 38,
  threshold: 36,
  result: "pass",
  calculation: ["Engineer, Acme, 2023-01 to present: 38 months, adds 38"],
  ...over,
});

export const application = (over: Partial<Application> = {}): Application => ({
  application_id: "APP-5001",
  requisition_id: "REQ-1",
  submitted_on: "2026-03-02",
  status: "waiting",
  attempts: 0,
  max_attempts: 2,
  run_id: null,
  thread_id: null,
  copy_of: null,
  screening_answers: [{ question_id: "SQ1", answer: "yes" }],
  resume_text: "Senior engineer. Built LLM apps.",
  cover_letter: "I would like to join.",
  links: [{ type: "github", url: "https://example.com/gh" }],
  screen: null,
  months: null,
  sign_off: null,
  released_at: null,
  ...over,
});

export const recruiters = [
  {
    recruiter_id: "REC-01",
    name: "Dana Ortiz",
    role: "Senior recruiter",
    can_sign_off_rejections: true,
  },
  {
    recruiter_id: "REC-03",
    name: "Sam Lee",
    role: "Coordinator",
    can_sign_off_rejections: false,
  },
];

export const step = (id: number, kind: Step["kind"], detail: string): Step => ({
  step_id: id,
  at: "2026-11-05T10:00:00+00:00",
  kind,
  detail,
});

export const run = (over: Partial<Run> = {}): Run => ({
  run_id: "run-1",
  number: 1,
  kind: "dispatch",
  at_once: 3,
  set: null,
  tiny: null,
  model: "openai/gpt-6-luna",
  effort: "low",
  status: "running",
  client_retries: null,
  summary: null,
  started_at: "2026-11-05T10:00:00+00:00",
  finished_at: null,
  applications: [],
  cost: 0,
  seconds: null,
  ...over,
});

export const measures = (over: Partial<Measures> = {}): Measures => ({
  decision_accuracy: 0.8,
  accuracy: 0.6,
  mistake_cost: 2190,
  straight_through: 0.6,
  cost: 0.155,
  cost_per_application: 0.031,
  seconds: 60,
  slowest: 50,
  seconds_per_application: 28,
  failed_attempts: 1,
  parked: 2,
  forced: 3,
  checked: 4,
  ...over,
});

export const evaluation = (over: Partial<Evaluation> = {}): Evaluation => ({
  ...run({ kind: "evaluation", set: "evaluation", tiny: false }),
  status: "finished",
  measures: measures(),
  ...over,
});

export const evaluationRow = (
  over: Partial<EvaluationRow> = {},
): EvaluationRow => ({
  application_id: "APP-9001",
  original_id: "APP-5001",
  status: "decided",
  recruiter_decision: "approve",
  agent_decision: "approve",
  score: 72.4,
  misses: [],
  mistake_cost: 0,
  cost: 0.031,
  seconds: 28,
  ...over,
});
