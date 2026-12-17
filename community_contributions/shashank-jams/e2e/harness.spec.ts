import { expect, test } from "@playwright/test";
import { post } from "./api";

test("the queue page follows a dispatch without a reload", async ({
  page,
  request,
}) => {
  const run = (await post(request, "/runs", {
    kind: "dispatch",
    at_once: 2,
    set: null,
    tiny: null,
    model: "stand-in",
    effort: "low",
  })) as { run_id: string };
  const start = `/runs/${run.run_id}/applications`;
  await post(request, `${start}/APP-5021/start`, { thread_id: "e2e-run-1" });
  await page.goto("/");
  await expect(page.getByText("2 at once")).toBeVisible();
  const states = page.getByTestId("run-application-status");
  await expect(states).toHaveText(["In progress"]);
  await expect(page.getByRole("status")).toHaveText("Running");

  await post(request, `${start}/APP-5022/start`, { thread_id: "e2e-run-2" });
  await post(request, "/applications/APP-5021/fail", {
    error: "First failure",
  });
  await expect(states).toHaveText(["Waiting", "In progress"]);

  await post(request, "/applications/APP-5022/fail", {
    error: "First failure",
  });
  await post(request, `/runs/${run.run_id}/finish`, { client_retries: 0 });
  await expect(page.getByRole("status")).toHaveText("Finished");
  await expect(
    page.getByText("Approved 0, rejected 0, held 0. Back in the queue"),
  ).toBeVisible();
});

test("read steps recorded through the API show with their section", async ({
  page,
  request,
}) => {
  await page.goto("/#/applications/APP-5023");
  await post(request, "/applications/APP-5023/steps", {
    kind: "read",
    detail: "rubric-3: Knock-outs",
  });
  await post(request, "/applications/APP-5023/steps", {
    kind: "read",
    detail: "job-description-3: Required",
  });
  await expect(page.getByText("Rubric 3. Knock-outs")).toBeVisible();
  await expect(page.getByText("Job description 3. Required")).toBeVisible();
});

test("an application that fails twice goes back to the queue, then to a recruiter", async ({
  page,
  request,
}) => {
  const id = "APP-5024";
  await page.goto(`/#/applications/${id}`);
  await expect(page.getByText("Not screened yet")).toBeVisible();

  await post(request, `/applications/${id}/start`, { thread_id: "e2e-1" });
  await post(request, `/applications/${id}/fail`, { error: "First failure" });
  await expect(
    page.getByText("Back in the queue (attempt 1 of 2)"),
  ).toBeVisible();
  await expect(page.getByTestId("last-error")).toHaveText("First failure");

  await post(request, `/applications/${id}/start`, { thread_id: "e2e-2" });
  await post(request, `/applications/${id}/fail`, { error: "Second failure" });
  await expect(
    page.getByText("Left for a recruiter after 2 failed attempts"),
  ).toBeVisible();
  await expect(page.getByTestId("last-error")).toHaveText("Second failure");
  await expect(page.locator("li.step.error")).toHaveCount(2);
});
