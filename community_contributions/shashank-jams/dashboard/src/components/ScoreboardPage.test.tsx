import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { evaluation, measures, stubFetch } from "../test-data";
import { ScoreboardPage } from "./ScoreboardPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("lists the evaluations as the backend sends them, each opening to its page", async () => {
  stubFetch({
    "GET /evaluations": [
      evaluation({ run_id: "run-4", number: 4 }),
      evaluation({ run_id: "run-9", number: 9 }),
    ],
  });
  render(<ScoreboardPage />);
  const links = await screen.findAllByRole("link", { name: /^Evaluation \d/ });
  expect(links.map((l) => l.textContent)).toEqual([
    "Evaluation 4",
    "Evaluation 9",
  ]);
  expect(links[0]?.getAttribute("href")).toBe("#/scoreboard/run-4");
});

it("shows what the evaluation ran and every measure", async () => {
  stubFetch({
    "GET /evaluations": [
      evaluation({
        at_once: 5,
        set: "held_out",
        tiny: true,
        model: "openai/gpt-6-luna",
        effort: "low",
      }),
    ],
  });
  render(<ScoreboardPage />);
  const card = await screen.findByTestId("evaluation-run-1");
  const text = (id: string) => within(card).getByTestId(id).textContent;
  expect(text("set")).toBe("Held-out set, tiny");
  expect(text("at-once")).toBe("5");
  expect(text("model")).toBe("openai/gpt-6-luna");
  expect(text("effort")).toBe("low");
  expect(text("status")).toBe("Finished");
  expect(text("decision_accuracy")).toBe("80.0%");
  expect(text("accuracy")).toBe("60.0%");
  expect(text("mistake_cost")).toBe("$2,190.00");
  expect(text("straight_through")).toBe("60.0%");
  expect(text("cost")).toBe("$0.1550");
  expect(text("cost_per_application")).toBe("$0.0310");
  expect(text("seconds")).toBe("60.0 s");
  expect(text("slowest")).toBe("50.0 s");
  const slowest = within(card).getByText("Slowest application (worked)");
  expect(slowest.nextElementSibling?.textContent).toBe("50.0 s");
  const first = within(card).getByText("Seconds, first start to last finish");
  expect(first.nextElementSibling?.textContent).toBe("60.0 s");
  expect(text("seconds_per_application")).toBe("28.0 s");
  expect(text("failed_attempts")).toBe("1");
  expect(text("parked")).toBe("2");
  expect(text("forced")).toBe("3");
  expect(text("checked")).toBe("4");
});

it("shows a stopped evaluation as stopped", async () => {
  stubFetch({
    "GET /evaluations": [
      evaluation({ status: "stopped", measures: measures({ seconds: null }) }),
    ],
  });
  render(<ScoreboardPage />);
  expect((await screen.findByTestId("status")).textContent).toBe("Stopped");
  expect(screen.getByTestId("seconds").textContent).toBe("None");
});

it("says when there is no evaluation yet", async () => {
  stubFetch({ "GET /evaluations": [] });
  render(<ScoreboardPage />);
  expect(await screen.findByText("No evaluation yet")).toBeDefined();
});

it("shows the backend's refusal", async () => {
  stubFetch({});
  render(<ScoreboardPage />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "No route GET /evaluations",
  );
});

it("polls while an evaluation is running and stops when it has finished", async () => {
  vi.useFakeTimers();
  try {
    let polls = 0;
    const fetchStub = stubFetch({
      "GET /evaluations": () => {
        polls += 1;
        return [evaluation({ status: polls > 2 ? "finished" : "running" })];
      },
    });
    render(<ScoreboardPage />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByTestId("status").textContent).toBe("Running");
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByTestId("status").textContent).toBe("Running");
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByTestId("status").textContent).toBe("Finished");
    const calls = fetchStub.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(fetchStub.mock.calls).toHaveLength(calls);
  } finally {
    vi.useRealTimers();
  }
});

it("keeps polling after a start until the new evaluation appears", async () => {
  vi.useFakeTimers();
  try {
    let started = false;
    let polls = 0;
    const fetchStub = stubFetch({
      "POST /evaluations": () => {
        started = true;
        return { at_once: 3, set: "evaluation", tiny: false };
      },
      "GET /evaluations": () => {
        if (started) polls += 1;
        const old = evaluation({ run_id: "run-1", number: 1 });
        return started && polls > 1
          ? [evaluation({ run_id: "run-2", number: 2 }), old]
          : [old];
      },
    });
    render(<ScoreboardPage />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.queryByText("Evaluation 2")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start evaluation" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.queryByText("Evaluation 2")).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByText("Evaluation 2")).toBeDefined();
    const calls = fetchStub.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(fetchStub.mock.calls).toHaveLength(calls);
  } finally {
    vi.useRealTimers();
  }
});

it("says so and stops polling when a started evaluation never appears", async () => {
  vi.useFakeTimers();
  try {
    const fetchStub = stubFetch({
      "POST /evaluations": { at_once: 3, set: "evaluation", tiny: false },
      "GET /evaluations": [evaluation({ run_id: "run-1", number: 1 })],
    });
    render(<ScoreboardPage />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    fireEvent.click(screen.getByRole("button", { name: "Start evaluation" }));
    // The start has gone through (a GET, the POST, then a GET again).
    await vi.waitFor(() => {
      expect(fetchStub.mock.calls.length).toBeGreaterThanOrEqual(3);
    });
    await act(() => vi.advanceTimersByTimeAsync(20000));
    expect(screen.queryByRole("alert")).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(11000));
    expect(screen.getByRole("alert").textContent).toBe(
      "The evaluation hasn't appeared yet; see the agent's log.",
    );
    const calls = fetchStub.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(10000));
    expect(fetchStub.mock.calls).toHaveLength(calls);

    // Starting again restarts the wait: the page gives up a second time.
    fireEvent.click(screen.getByRole("button", { name: "Start evaluation" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.queryByRole("alert")).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(31000));
    expect(screen.getByRole("alert").textContent).toBe(
      "The evaluation hasn't appeared yet; see the agent's log.",
    );
    const again = fetchStub.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(10000));
    expect(fetchStub.mock.calls).toHaveLength(again);
  } finally {
    vi.useRealTimers();
  }
});
