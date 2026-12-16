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
    | "error";
  detail: string;
}

export interface Recruiter {
  recruiter_id: string;
  name: string;
  role: string;
  can_sign_off_rejections: boolean;
}

export interface Instructions {
  queue: string;
  screen: string;
}

export type TodoState = "to_do" | "in_progress" | "done" | "left_for_recruiter";

export interface Todo {
  application_id: string;
  state: TodoState;
}

export interface Run {
  run_id: string;
  cap: number;
  started_at: string;
  finished_at: string | null;
  todos: Todo[];
  summary: string | null;
}
