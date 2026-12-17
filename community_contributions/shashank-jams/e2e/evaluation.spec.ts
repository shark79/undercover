import { expect, test } from "@playwright/test";
import { agentCalls, playAgent, post, screenBody } from "./api";

test("an evaluation started from the scoreboard reaches the agent's service with its set, tiny and N", async ({
  page,
  request,
}) => {
  await page.goto("/#/scoreboard");
  await page.getByLabel("Set").selectOption("held_out");
  await page.getByLabel("Size").selectOption("tiny");
  await page.getByLabel("At once").fill("5");
  await page.getByRole("button", { name: "Start evaluation" }).click();
  await expect
    .poll(() => agentCalls(request))
    .toContain(
      'POST /api/evaluations {"at_once":5,"set":"held_out","tiny":true}',
    );
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the scoreboard shows an evaluation played out through the API, and its page shows each application", async ({
  page,
  request,
}) => {
  const run = (await post(request, "/runs", {
    kind: "evaluation",
    at_once: 2,
    set: "evaluation",
    tiny: true,
    model: "stand-in",
    effort: "low",
  })) as { run_id: string; applications: { application_id: string }[] };
  const copy = run.applications[0]?.application_id ?? "";
  await playAgent(request, copy, screenBody("approve", 3), run.run_id);
  await post(request, "/model-calls", {
    application_id: copy,
    run_id: run.run_id,
    input_tokens: 100,
    output_tokens: 20,
    cost: 0.0123,
    seconds: 1.5,
  });
  await post(request, "/work", {
    application_id: copy,
    run_id: run.run_id,
    started_at: "2026-11-05T10:00:00+00:00",
    finished_at: "2026-11-05T10:00:12+00:00",
  });
  await post(request, `/runs/${run.run_id}/finish`, { client_retries: 0 });

  await page.goto("/#/scoreboard");
  const card = page.getByTestId(`evaluation-${run.run_id}`);
  await expect(card.getByTestId("status")).toHaveText("Finished");
  await expect(card.getByTestId("set")).toHaveText("Evaluation set, tiny");
  await expect(card.getByTestId("at-once")).toHaveText("2");
  await expect(card.getByTestId("cost")).toHaveText("$0.0123");
  await expect(card.getByTestId("seconds")).toHaveText("12.0 s");
  await expect(card.getByTestId("slowest")).toHaveText("12.0 s");
  await expect(card.getByTestId("straight_through")).toHaveText("20.0%");

  await card.getByRole("link", { name: /^Evaluation/ }).click();
  await expect(page).toHaveURL(new RegExp(`#/scoreboard/${run.run_id}$`));
  await expect(page.getByTestId("cost")).toHaveText("$0.0123");
  await expect(page.locator("[data-testid^=row-E]")).toHaveCount(5);
  const row = page.getByTestId(`row-${copy}`);
  await expect(row.getByTestId("agent")).toHaveText("Approve");
  await expect(row.getByTestId("row-cost")).toHaveText("$0.0123");
  await expect(row.getByTestId("row-seconds")).toHaveText("12.0 s");
  await expect(page.getByText("No screen")).toHaveCount(4);

  await row.getByRole("link", { name: copy }).click();
  await expect(page).toHaveURL(new RegExp(`#/applications/${copy}$`));
  await expect(page.getByRole("heading", { name: copy })).toBeVisible();
});
