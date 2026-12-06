import { expect, test } from "@playwright/test";
import { playAgent, post, screenBody } from "./api";

test("a rejection waits for sign-off, then is signed off and released", async ({
  page,
  request,
}) => {
  await playAgent(request, "APP-5004", screenBody("reject", 2));
  await page.goto("/#/applications/APP-5004");
  await expect(
    page.getByText("Waiting for sign-off", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Release decision" }),
  ).toHaveCount(0);
  await expect(page.getByRole("radio", { name: /REC-03/ })).toBeDisabled();

  await page.getByRole("radio", { name: /REC-01/ }).check();
  await page.getByRole("button", { name: "Sign off" }).click();
  await expect(page.getByText("Decided", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Release decision" }).click();
  await expect(page.getByText(/^Released /)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Release decision" }),
  ).toHaveCount(0);
});

test("steps recorded through the API appear in order without a reload", async ({
  page,
  request,
}) => {
  await playAgent(request, "APP-5005");
  await page.goto("/#/applications/APP-5005");
  await expect(page.getByText("In progress", { exact: true })).toBeVisible();
  const details = page.locator(".step-detail");
  await expect(details).toHaveCount(1);

  await post(request, "/applications/APP-5005/steps", {
    kind: "tool_call",
    detail: "get_screening_input",
  });
  await post(request, "/applications/APP-5005/steps", {
    kind: "tool_result",
    detail: "Resume text and answers",
  });
  await expect(details).toHaveCount(3, { timeout: 6000 });
  await expect(details.nth(1)).toHaveText("get_screening_input");
  await expect(details.nth(2)).toHaveText("Resume text and answers");
});

test("the instructions page shows the agent's instructions and nothing to edit", async ({
  page,
  request,
}) => {
  const { queue, screen } = (await (
    await request.get("/api/instructions")
  ).json()) as { queue: string; screen: string };
  await page.goto("/");
  await page.getByRole("link", { name: "Instructions" }).click();
  await expect(page.locator("pre")).toHaveText([queue, screen]);
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button")).toHaveCount(0);
});
