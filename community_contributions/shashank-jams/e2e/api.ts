import type { APIRequestContext } from "@playwright/test";

const API = "http://127.0.0.1:8110/api";

export function screenBody(decision: "approve" | "reject", rating: number) {
  return {
    knockouts: { K1: "pass", K2: "pass", K3: "pass", K4: "pass" },
    ratings: Object.fromEntries(
      Array.from({ length: 8 }, (_, i) => [
        `C${(i + 1).toString()}`,
        {
          rating,
          evidence: `Shipped work that supports C${(i + 1).toString()}`,
        },
      ]),
    ),
    hold_reasons: [],
    decision,
    reference: ["C1", "C3"],
    rationale: "The candidate meets the bar on C1 and C3.",
  };
}

export async function post(
  request: APIRequestContext,
  path: string,
  data: object,
) {
  const response = await request.post(`${API}${path}`, { data });
  if (!response.ok()) throw new Error(`${path}: ${await response.text()}`);
  return (await response.json()) as unknown;
}

// One role on which K1 and K2 both pass, as screenBody says.
const ROLES = [
  {
    title: "Engineer, Acme",
    start: "2020-01",
    end: "present",
    kind: "full_time",
    engineering: true,
    ai_shipped: true,
  },
];

// Plays the agent's part: starts an application (inside a run, if given) and,
// when asked, counts its months, submits a screen and releases it if the
// backend lets it through now.
export async function playAgent(
  request: APIRequestContext,
  id: string,
  screen?: ReturnType<typeof screenBody>,
  runId?: string,
) {
  const start = runId
    ? `/runs/${runId}/applications/${id}/start`
    : `/applications/${id}/start`;
  await post(request, start, { thread_id: `e2e-${id}` });
  if (!screen) return;
  await post(request, `/applications/${id}/months`, { roles: ROLES });
  const screened = (await post(
    request,
    `/applications/${id}/screen`,
    screen,
  )) as {
    status: string;
  };
  if (screened.status === "in_progress")
    await post(request, `/applications/${id}/release`, {});
}

// The calls the stand-in for the agent's service has had.
export async function agentCalls(request: APIRequestContext) {
  const response = await request.get("http://127.0.0.1:8112/calls");
  return (await response.json()) as string[];
}

// The newest dispatch the backend has, or null.
export async function latestDispatch(request: APIRequestContext) {
  const response = await request.get(`${API}/runs/latest-dispatch`);
  return (await response.json()) as { run_id: string } | null;
}
