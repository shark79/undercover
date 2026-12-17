export type Status =
  | "waiting"
  | "in_progress"
  | "waiting_for_sign_off"
  | "decided"
  | "left_for_recruiter";
export type Decision = "approve" | "reject" | "hold";
export type Outcome = "pass" | "fail" | "unclear";

export interface Summary {
  application_id: string;
  submitted_on: string;
  status: Status;
  attempts: number;
  run_id: string | null;
  thread_id: string | null;
  decision: Decision | null;
  score: number | null;
}

export interface Answer {
  question_id: string;
  answer: string;
}

export interface Link {
  type: string;
  url: string;
}

export interface Rating {
  rating: number;
  evidence: string;
}

export interface Screen {
  knockouts: Record<"K1" | "K2" | "K3" | "K4", Outcome>;
  ratings: Record<string, Rating>;
  hold_reasons: string[];
  decision: Decision;
  reference: string[];
  rationale: string;
  score: number;
  requires_sign_off: boolean;
}

export interface Count {
  months: number | null;
  shortest: number;
  longest: number | null;
  threshold: number;
  result: Outcome;
  calculation: string[];
}

export interface Months {
  K1: Count;
  K2: Count;
}

export interface SignOff {
  recruiter_id: string;
  name: string;
  at: string;
}

export interface Application {
  application_id: string;
  requisition_id: string;
  submitted_on: string;
  status: Status;
  attempts: number;
  max_attempts: number;
  run_id: string | null;
  thread_id: string | null;
  copy_of: string | null;
  screening_answers: Answer[];
  resume_text: string;
  cover_letter: string;
  links: Link[];
  screen: Screen | null;
  months: Months | null;
  sign_off: SignOff | null;
  released_at: string | null;
}

export interface PreviousApplication {
  application_id: string;
  requisition_id: string;
  title: string;
  applied_on: string;
  stage_reached: string;
  outcome: string;
  reason_code: string;
}

export interface Step {
  step_id: number;
  at: string;
  kind:
    | "start"
    | "tool_call"
    | "tool_result"
    | "reply"
    | "read"
    | "release"
    | "error"
    | "carry_on"
    | "parked";
  detail: string;
}

export interface Recruiter {
  recruiter_id: string;
  name: string;
  role: string;
  can_sign_off_rejections: boolean;
}

export interface Instructions {
  screen: string;
}

export type RunStatus = "running" | "finished" | "stopped";

export interface RunApplication {
  application_id: string;
  status: Status;
  cost: number;
  seconds: number;
}

export interface Run {
  run_id: string;
  number: number;
  kind: "dispatch" | "evaluation";
  at_once: number;
  set: LabelledSet | null;
  tiny: boolean | null;
  model: string;
  effort: string;
  status: RunStatus;
  client_retries: number | null;
  summary: string | null;
  started_at: string;
  finished_at: string | null;
  applications: RunApplication[];
  cost: number;
  seconds: number | null;
}

export interface StartedDispatch {
  at_once: number;
}

export type LabelledSet = "evaluation" | "held_out";

export interface Measures {
  decision_accuracy: number;
  accuracy: number;
  mistake_cost: number;
  straight_through: number;
  cost: number;
  cost_per_application: number;
  seconds: number | null;
  slowest: number | null;
  seconds_per_application: number | null;
  failed_attempts: number;
  parked: number;
  forced: number;
  checked: number;
}

export interface Evaluation extends Run {
  measures: Measures;
}

export interface EvaluationRow {
  application_id: string;
  original_id: string;
  status: Status;
  recruiter_decision: Decision;
  agent_decision: Decision | null;
  score: number | null;
  misses: string[];
  mistake_cost: number;
  cost: number;
  seconds: number | null;
}

export interface EvaluationDetail extends Evaluation {
  rows: EvaluationRow[];
}

export interface StartedEvaluation {
  at_once: number;
  set: LabelledSet;
  tiny: boolean;
}
