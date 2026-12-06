import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { run, stubFetch, summary } from "../test-data";
import { QueuePage } from "./QueuePage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("lists applications with status, decision and a one-decimal score", async () => {
  stubFetch({
    "GET /runs/latest": null,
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
    "GET /runs/latest": null,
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

it("shows the run's to-do list and polls it until the run finishes", async () => {
  vi.useFakeTimers();
  try {
    let polls = 0;
    const fetchStub = stubFetch({
      "GET /applications": () => [
        summary({ status: polls > 0 ? "left_for_recruiter" : "waiting" }),
      ],
      "GET /runs/latest": () => {
        polls += 1;
        return run({
          finished_at: polls > 2 ? "2026-11-05T10:05:00+00:00" : null,
          summary: polls > 2 ? "All done." : null,
          todos: [
            {
              application_id: "APP-5001",
              state: polls > 1 ? "done" : "in_progress",
            },
          ],
        });
      },
    });
    render(<QueuePage />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getAllByTestId("todo-state")[0]?.textContent).toBe(
      "In progress",
    );
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getAllByTestId("todo-state")[0]?.textContent).toBe("Done");
    expect(
      screen.getByTestId("count-left_for_recruiter").textContent,
    ).toContain("1");
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByText("All done.")).toBeDefined();
    const calls = fetchStub.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(fetchStub.mock.calls).toHaveLength(calls);
  } finally {
    vi.useRealTimers();
  }
});

it("shows no run yet when there has been none", async () => {
  stubFetch({ "GET /applications": [summary()], "GET /runs/latest": null });
  render(<QueuePage />);
  expect(await screen.findByText("No run yet")).toBeDefined();
});
