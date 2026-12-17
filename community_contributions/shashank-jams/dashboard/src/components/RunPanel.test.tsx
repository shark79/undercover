import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { run } from "../test-data";
import { RunPanel } from "./RunPanel";

afterEach(cleanup);

it("says when there has been no dispatch", () => {
  render(<RunPanel run={null} />);
  expect(screen.getByText("No dispatch yet")).toBeDefined();
});

it("shows N at once, the status and each application with where it stands", () => {
  render(
    <RunPanel
      run={run({
        number: 2,
        at_once: 5,
        applications: [
          {
            application_id: "APP-5001",
            status: "decided",
            cost: 0,
            seconds: 0,
          },
          {
            application_id: "APP-5002",
            status: "in_progress",
            cost: 0,
            seconds: 0,
          },
          {
            application_id: "APP-5003",
            status: "left_for_recruiter",
            cost: 0,
            seconds: 0,
          },
        ],
      })}
    />,
  );
  expect(screen.getByText("Dispatch 2")).toBeDefined();
  expect(screen.getByText("5 at once")).toBeDefined();
  expect(screen.getByRole("status").textContent).toBe("Running");
  const link = screen.getByRole("link", { name: "APP-5002" });
  expect(link.getAttribute("href")).toBe("#/applications/APP-5002");
  const states = screen
    .getAllByTestId("run-application-status")
    .map((s) => s.textContent);
  expect(states).toEqual(["Decided", "In progress", "Left for a recruiter"]);
  expect(screen.queryByText("Summary")).toBeNull();
});

it("shows the summary once the dispatch has finished", () => {
  render(
    <RunPanel
      run={run({
        status: "finished",
        finished_at: "2026-11-05T10:05:00+00:00",
        summary: "Approved 5, rejected 0, held 0.",
      })}
    />,
  );
  expect(screen.getByText("Approved 5, rejected 0, held 0.")).toBeDefined();
  expect(screen.getByRole("status").textContent).toBe("Finished");
});

it("shows a stopped dispatch as stopped", () => {
  render(<RunPanel run={run({ status: "stopped" })} />);
  expect(screen.getByRole("status").textContent).toBe("Stopped");
});
