import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { run } from "../test-data";
import { RunPanel } from "./RunPanel";

afterEach(cleanup);

it("says when there has been no run", () => {
  render(<RunPanel run={null} />);
  expect(screen.getByText("No run yet")).toBeDefined();
});

it("shows the cap, the progress and each item with its state", () => {
  render(
    <RunPanel
      run={run({
        todos: [
          { application_id: "APP-5001", state: "done" },
          { application_id: "APP-5002", state: "in_progress" },
          { application_id: "APP-5003", state: "to_do" },
          { application_id: "APP-5004", state: "left_for_recruiter" },
        ],
      })}
    />,
  );
  expect(screen.getByText("1 of 4 done")).toBeDefined();
  expect(screen.getByText("Cap of 5 applications")).toBeDefined();
  const link = screen.getByRole("link", { name: "APP-5002" });
  expect(link.getAttribute("href")).toBe("#/applications/APP-5002");
  const states = screen.getAllByTestId("todo-state").map((s) => s.textContent);
  expect(states).toEqual([
    "Done",
    "In progress",
    "To do",
    "Left for a recruiter",
  ]);
  expect(screen.getByText("Left for a recruiter").className).toContain(
    "left_for_recruiter",
  );
  expect(screen.queryByText("Summary")).toBeNull();
});

it("shows the summary once the run has finished", () => {
  render(
    <RunPanel
      run={run({
        finished_at: "2026-11-05T10:05:00+00:00",
        summary: "Screened 5 applications.",
        todos: [{ application_id: "APP-5001", state: "done" }],
      })}
    />,
  );
  expect(screen.getByText("Screened 5 applications.")).toBeDefined();
  expect(screen.getByText("1 of 1 done")).toBeDefined();
});
