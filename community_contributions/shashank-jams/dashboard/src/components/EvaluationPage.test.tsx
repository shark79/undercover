import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { evaluation, evaluationRow, stubFetch } from "../test-data";
import type { EvaluationRow } from "../types";
import { EvaluationPage } from "./EvaluationPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function show(rows: EvaluationRow[], over = {}) {
  stubFetch({
    "GET /evaluations/run-1": { ...evaluation(over), rows },
  });
  render(<EvaluationPage id="run-1" />);
}

it("shows the measures and a way back to the scoreboard", async () => {
  show([]);
  expect((await screen.findByTestId("mistake_cost")).textContent).toBe(
    "$2,190.00",
  );
  expect(screen.getByTestId("decision_accuracy").textContent).toBe("80.0%");
  const back = screen.getByRole("link", { name: "Back to the scoreboard" });
  expect(back.getAttribute("href")).toBe("#/scoreboard");
});

it("shows the recruiter's decision beside the agent's, with the cost and time, each linked", async () => {
  show([
    evaluationRow({
      application_id: "APP-9001",
      original_id: "APP-5001",
      recruiter_decision: "approve",
      agent_decision: "hold",
      score: 61.5,
      cost: 0.0123,
      seconds: 12,
    }),
  ]);
  const row = await screen.findByTestId("row-APP-9001");
  expect(within(row).getByTestId("recruiter").textContent).toBe("Approve");
  expect(within(row).getByTestId("agent").textContent).toBe("Hold");
  expect(within(row).getByTestId("row-score").textContent).toBe("61.5");
  expect(within(row).getByTestId("row-cost").textContent).toBe("$0.0123");
  expect(within(row).getByTestId("row-seconds").textContent).toBe("12.0 s");
  const link = within(row).getByRole("link", { name: "APP-9001" });
  expect(link.getAttribute("href")).toBe("#/applications/APP-9001");
  expect(within(row).getByText("APP-5001")).toBeDefined();
});

it("marks the misses with what was missed, and leaves a right row unmarked", async () => {
  show([
    evaluationRow({ application_id: "APP-9001" }),
    evaluationRow({
      application_id: "APP-9002",
      agent_decision: "reject",
      misses: ["decision", "score_band"],
      mistake_cost: 2000,
    }),
    evaluationRow({
      application_id: "APP-9003",
      agent_decision: null,
      score: null,
      misses: ["no screen"],
      mistake_cost: 40,
      seconds: null,
    }),
  ]);
  const right = await screen.findByTestId("row-APP-9001");
  const wrong = screen.getByTestId("row-APP-9002");
  expect(right.className).not.toContain("miss");
  expect(within(right).queryByTestId("misses")).toBeNull();
  expect(wrong.className).toContain("miss");
  expect(within(wrong).getByTestId("misses").textContent).toBe(
    "Decision, Score band",
  );
  expect(within(wrong).getByTestId("row-mistake-cost").textContent).toBe(
    "$2,000.00",
  );
  const none = screen.getByTestId("row-APP-9003");
  expect(within(none).getByTestId("agent").textContent).toBe("No decision");
  expect(within(none).getByTestId("misses").textContent).toBe("No screen");
  expect(within(none).getByTestId("row-seconds").textContent).toBe("None");
});

it("shows a stopped evaluation as stopped, with the applications it got to", async () => {
  show([evaluationRow({ agent_decision: null, misses: ["no screen"] })], {
    status: "stopped",
  });
  expect((await screen.findByTestId("status")).textContent).toBe("Stopped");
  expect(screen.getByTestId("row-APP-9001")).toBeDefined();
});

it("shows the backend's refusal for an evaluation that doesn't exist", async () => {
  stubFetch({});
  render(<EvaluationPage id="nope" />);
  expect((await screen.findByRole("alert")).textContent).toContain("No route");
});

it("polls while the evaluation runs, updating its rows, and stops when it has finished", async () => {
  vi.useFakeTimers();
  try {
    let polls = 0;
    const fetchStub = stubFetch({
      "GET /evaluations/run-1": () => {
        polls += 1;
        return {
          ...evaluation({ status: polls > 1 ? "finished" : "running" }),
          rows: [
            evaluationRow({
              agent_decision: polls > 1 ? "hold" : null,
              misses: polls > 1 ? [] : ["no screen"],
            }),
          ],
        };
      },
    });
    render(<EvaluationPage id="run-1" />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByTestId("status").textContent).toBe("Running");
    expect(screen.getByTestId("agent").textContent).toBe("No decision");
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByTestId("status").textContent).toBe("Finished");
    expect(screen.getByTestId("agent").textContent).toBe("Hold");
    const calls = fetchStub.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(fetchStub.mock.calls).toHaveLength(calls);
  } finally {
    vi.useRealTimers();
  }
});
