import { expect, test } from "@playwright/test";
import { playAgent, screenBody } from "./api";

test("the queue lists 25 applications and opens one", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: /^APP-/ })).toHaveCount(25);
  await page.getByRole("link", { name: "APP-5001" }).click();
  await expect(page).toHaveURL(/#\/applications\/APP-5001$/);
  await expect(page.getByRole("heading", { name: "Resume" })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Screening answers" }),
  ).toBeVisible();
  await expect(page.getByText("SQ1", { exact: true })).toBeVisible();
  await expect(page.getByText("Not screened yet")).toBeVisible();
});

test("a screen the agent submits shows in full", async ({ page, request }) => {
  await playAgent(request, "APP-5003", screenBody("approve", 3));
  await page.goto("/#/applications/APP-5003");
  await expect(page.getByTestId("knockout")).toHaveCount(4);
  await expect(page.getByTestId("rating")).toHaveCount(8);
  await expect(page.getByText("60.0")).toBeVisible();
  await expect(
    page.getByText("The candidate meets the bar on C1 and C3."),
  ).toBeVisible();
  await expect(page.getByText("Decided")).toBeVisible();
  await expect(page.getByTestId("months")).toHaveCount(2);
  await expect(
    page.getByText("Engineer, Acme, 2020-01 to present"),
  ).toHaveCount(2);
});
