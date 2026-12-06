import { expect, test } from "@playwright/test";
import { post, put } from "./api";

test("the queue page follows a run's to-do list without a reload", async ({
  page,
  request,
}) => {
  const run = (await post(request, "/runs", { cap: 2 })) as { run_id: string };
  await put(request, `/runs/${run.run_id}/todos`, {
    todos: [
      { application_id: "APP-5021", state: "in_progress" },
      { application_id: "APP-5022", state: "to_do" },
    ],
  });
  await page.goto("/");
  const states = page.getByTestId("todo-state");
  await expect(states).toHaveText(["In progress", "To do"]);
  await expect(page.getByText("0 of 2 done")).toBeVisible();

  await put(request, `/runs/${run.run_id}/todos`, {
    todos: [
      { application_id: "APP-5021", state: "done" },
      { application_id: "APP-5022", state: "in_progress" },
    ],
  });
  await expect(states).toHaveText(["Done", "In progress"]);
  await expect(page.getByText("1 of 2 done")).toBeVisible();

  await post(request, `/runs/${run.run_id}/finish`, {
    summary: "Screened two applications.",
  });
  await expect(page.getByText("Screened two applications.")).toBeVisible();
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
    page.getByText("Left for a recruiter after two failed attempts"),
  ).toBeVisible();
  await expect(page.getByTestId("last-error")).toHaveText("Second failure");
  await expect(page.locator("li.step.error")).toHaveCount(2);
});
