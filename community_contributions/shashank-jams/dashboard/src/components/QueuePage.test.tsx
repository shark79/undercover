import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { stubFetch, summary } from "../test-data";
import { QueuePage } from "./QueuePage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("lists applications with status, decision and a one-decimal score", async () => {
  stubFetch({
    "GET /applications": [
      summary(),
      summary({
        application_id: "APP-5002",
        status: "decided",
        decision: "approve",
        score: 72,
      }),
      summary({ application_id: "APP-5003", status: "in_progress" }),
    ],
  });
  render(<QueuePage />);
  const link = await screen.findByRole("link", { name: "APP-5002" });
  expect(link.getAttribute("href")).toBe("#/applications/APP-5002");
  const row = link.closest("tr");
  if (!row) throw new Error("no row");
  expect(within(row).getByText("72.0")).toBeDefined();
  expect(within(row).getByText("Approve")).toBeDefined();
  expect(screen.getAllByRole("row")).toHaveLength(4);
});

it("counts applications by status", async () => {
  stubFetch({
    "GET /applications": [
      summary(),
      summary({ application_id: "APP-5002" }),
      summary({ application_id: "APP-5003", status: "decided" }),
    ],
  });
  render(<QueuePage />);
  await screen.findByRole("table");
  expect(screen.getByTestId("count-waiting").textContent).toContain("2");
  expect(screen.getByTestId("count-decided").textContent).toContain("1");
});

it("shows the error when the queue can't load", async () => {
  stubFetch({});
  render(<QueuePage />);
  expect(await screen.findByRole("alert")).toBeDefined();
});
