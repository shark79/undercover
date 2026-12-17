import { expect, test } from "@playwright/test";
import { agentCalls, latestDispatch, post } from "./api";

const STAND_IN = "http://127.0.0.1:8112";

test("a dispatch started from the queue page reaches the agent's service with N", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await page.getByLabel("At once").fill("4");
  await page.getByRole("button", { name: "Start dispatch" }).click();
  await expect
    .poll(() => agentCalls(request))
    .toContain('POST /api/dispatches {"at_once":4}');
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the queue page shows the backend's refusal of N outside 1 to 25 and calls no service", async ({
  page,
  request,
}) => {
  const before = (await agentCalls(request)).length;
  await page.goto("/");
  await page.getByLabel("At once").fill("26");
  await page.getByRole("button", { name: "Start dispatch" }).click();
  await expect(page.getByRole("alert")).toHaveText(
    "N must be a whole number from 1 to 25.",
  );
  expect(await agentCalls(request)).toHaveLength(before);
});

test("with the agent's service down the page says so and nothing is written", async ({
  page,
  request,
}) => {
  const before = await latestDispatch(request);
  await request.post(`${STAND_IN}/down`);
  try {
    await page.goto("/");
    await page.getByRole("button", { name: "Start dispatch" }).click();
    await expect(page.getByRole("alert")).toHaveText(
      "The agent's service isn't running",
    );
    expect(await latestDispatch(request)).toEqual(before);
  } finally {
    await request.post(`${STAND_IN}/up`);
  }
});

test("the run panel shows each application's cost and time and the run's totals", async ({
  page,
  request,
}) => {
  const run = (await post(request, "/runs", {
    kind: "dispatch",
    at_once: 3,
    set: null,
    tiny: null,
    model: "stand-in",
    effort: "low",
  })) as { run_id: string };
  await post(request, `/runs/${run.run_id}/applications/APP-5025/start`, {
    thread_id: "e2e-panel",
  });
  await page.goto("/");
  await expect(page.getByTestId("run-cost")).toHaveText("$0.0000");

  await post(request, "/model-calls", {
    application_id: "APP-5025",
    run_id: run.run_id,
    input_tokens: 100,
    output_tokens: 20,
    cost: 0.0123,
    seconds: 1.5,
  });
  await post(request, "/work", {
    application_id: "APP-5025",
    run_id: run.run_id,
    started_at: "2026-11-05T10:00:00+00:00",
    finished_at: "2026-11-05T10:00:12+00:00",
  });
  await expect(page.getByTestId("run-application-cost")).toHaveText("$0.0123");
  await expect(page.getByTestId("run-application-seconds")).toHaveText(
    "12.0 s",
  );
  await expect(page.getByTestId("run-cost")).toHaveText("$0.0123");
  await expect(page.getByTestId("run-seconds")).toHaveText("12.0 s");
  await expect(page.getByRole("status")).toHaveText("Running");

  await post(request, `/runs/${run.run_id}/finish`, { client_retries: 0 });
  await expect(page.getByRole("status")).toHaveText("Finished");
  await expect(page.getByText(/^Approved 0, rejected 0, held 0/)).toBeVisible();
});
