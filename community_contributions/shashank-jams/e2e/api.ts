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

export async function put(
  request: APIRequestContext,
  path: string,
  data: object,
) {
  const response = await request.put(`${API}${path}`, { data });
  if (!response.ok()) throw new Error(`${path}: ${await response.text()}`);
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

// Plays the agent's part: starts an application and, when asked, counts its
// months and submits a screen.
export async function playAgent(
  request: APIRequestContext,
  id: string,
  screen?: ReturnType<typeof screenBody>,
) {
  await post(request, `/applications/${id}/start`, { thread_id: `e2e-${id}` });
  if (!screen) return;
  await post(request, `/applications/${id}/months`, { roles: ROLES });
  await post(request, `/applications/${id}/screen`, screen);
}
