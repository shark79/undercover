import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  application,
  count,
  recruiters,
  screen as makeScreen,
  step,
  stubFetch,
} from "../test-data";
import type { Step } from "../types";
import { ApplicationPage } from "./ApplicationPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const history = [
  {
    application_id: "APP-4001",
    requisition_id: "REQ-0",
    title: "Backend Engineer",
    applied_on: "2025-06-01",
    stage_reached: "screen",
    outcome: "rejected",
    reason_code: "K1",
  },
];

function routes(app = application(), steps: Step[] = []) {
  return {
    "GET /applications/APP-5001": app,
    "GET /applications/APP-5001/history": history,
    "GET /applications/APP-5001/steps": steps,
  };
}

it("shows an unscreened application with its material and no screen", async () => {
  stubFetch(routes());
  render(<ApplicationPage id="APP-5001" />);
  expect(await screen.findByText(/Built LLM apps/)).toBeDefined();
  expect(screen.getByText("SQ1")).toBeDefined();
  expect(screen.getByText("I would like to join.")).toBeDefined();
  expect(screen.getByRole("link", { name: "github" })).toBeDefined();
  expect(await screen.findByText(/Backend Engineer/)).toBeDefined();
  expect(screen.getByText("Not screened yet")).toBeDefined();
  expect(screen.queryByText("Months counted")).toBeNull();
});

it("shows the screen and the months count of a screened application", async () => {
  const months = { K1: count(), K2: count({ threshold: 12 }) };
  stubFetch(
    routes(application({ status: "decided", screen: makeScreen(), months })),
  );
  render(<ApplicationPage id="APP-5001" />);
  expect(await screen.findByText("72.4")).toBeDefined();
  expect(screen.getAllByTestId("rating")).toHaveLength(8);
  expect(screen.getByText("Months counted")).toBeDefined();
  expect(screen.getAllByTestId("months")).toHaveLength(2);
});

it("shows the error for a missing application", async () => {
  stubFetch({});
  render(<ApplicationPage id="APP-9999" />);
  expect((await screen.findByRole("alert")).textContent).toContain("No route");
});

it("links only http and https URLs and shows the rest as plain text", async () => {
  stubFetch(
    routes(
      application({
        links: [
          { type: "github", url: "https://example.com/gh" },
          { type: "site", url: "javascript:alert(1)" },
        ],
      }),
    ),
  );
  render(<ApplicationPage id="APP-5001" />);
  const link = await screen.findByRole("link", { name: "github" });
  expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  expect(screen.queryByRole("link", { name: "site" })).toBeNull();
  expect(screen.getByText(/javascript:alert\(1\)/)).toBeDefined();
});

it("polls every 2 seconds while waiting or in progress, and stops once decided", async () => {
  vi.useFakeTimers();
  try {
    let polls = 0;
    const fetchStub = stubFetch({
      "GET /applications/APP-5001": () =>
        application({
          status: (["waiting", "in_progress"] as const)[polls] ?? "decided",
        }),
      "GET /applications/APP-5001/history": [],
      "GET /applications/APP-5001/steps": () => {
        polls += 1;
        return [step(1, "tool_call", `call number ${polls.toString()}`)];
      },
    });
    render(<ApplicationPage id="APP-5001" />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText(/call number 1/)).toBeDefined();
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByText(/call number 2/)).toBeDefined();
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByText(/call number 3/)).toBeDefined();
    const calls = fetchStub.mock.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(fetchStub.mock.calls).toHaveLength(calls);
  } finally {
    vi.useRealTimers();
  }
});

it("shows the sign-off panel for a pending rejection and the release time after", async () => {
  stubFetch({
    ...routes(
      application({
        status: "waiting_for_sign_off",
        screen: makeScreen({ decision: "reject", requires_sign_off: true }),
      }),
    ),
    "GET /recruiters": recruiters,
  });
  render(<ApplicationPage id="APP-5001" />);
  expect(await screen.findByRole("button", { name: "Sign off" })).toBeDefined();
  expect(screen.queryByRole("button", { name: "Release decision" })).toBeNull();
});

it("after a sign-off, shows the application in progress for the agent to release", async () => {
  const pending = application({
    status: "waiting_for_sign_off",
    screen: makeScreen({ decision: "reject", requires_sign_off: true }),
  });
  const signed = {
    ...pending,
    status: "in_progress" as const,
    sign_off: {
      recruiter_id: "REC-01",
      name: "Avery Chen",
      at: "2026-11-05T09:00:00+00:00",
    },
  };
  stubFetch({
    ...routes(pending),
    "GET /recruiters": recruiters,
    "POST /applications/APP-5001/sign-off": signed,
  });
  render(<ApplicationPage id="APP-5001" />);
  fireEvent.click(await screen.findByRole("radio", { name: /REC-01/ }));
  fireEvent.click(screen.getByRole("button", { name: "Sign off" }));
  expect(await screen.findByText(/The agent releases it next/)).toBeDefined();
  expect(screen.getByText("In progress")).toBeDefined();
  expect(screen.queryByRole("button", { name: "Sign off" })).toBeNull();
});

it("says a failed application is back in the queue, with the last error", async () => {
  stubFetch(
    routes(application({ status: "waiting", attempts: 1 }), [
      step(1, "error", "The first error"),
      step(2, "error", "The model timed out"),
    ]),
  );
  render(<ApplicationPage id="APP-5001" />);
  expect(
    await screen.findByText("Back in the queue (attempt 1 of 2)"),
  ).toBeDefined();
  expect(screen.getByTestId("last-error").textContent).toBe(
    "The model timed out",
  );
  expect(screen.queryByText("Not screened yet")).toBeNull();
});

it("says an application is left for a recruiter after two failed attempts", async () => {
  stubFetch(
    routes(application({ status: "left_for_recruiter", attempts: 2 }), [
      step(1, "error", "The model timed out"),
    ]),
  );
  render(<ApplicationPage id="APP-5001" />);
  expect(
    await screen.findByText("Left for a recruiter after 2 failed attempts"),
  ).toBeDefined();
  expect(screen.getByTestId("last-error").textContent).toBe(
    "The model timed out",
  );
});

it("keeps polling a waiting application until it is left for a recruiter", async () => {
  vi.useFakeTimers();
  try {
    let polls = 0;
    stubFetch({
      "GET /applications/APP-5001": () => {
        polls += 1;
        return polls < 3
          ? application({ status: "waiting", attempts: 1 })
          : application({ status: "left_for_recruiter", attempts: 2 });
      },
      "GET /applications/APP-5001/history": [],
      "GET /applications/APP-5001/steps": [step(1, "error", "Failed")],
    });
    render(<ApplicationPage id="APP-5001" />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText(/Back in the queue/)).toBeDefined();
    await act(() => vi.advanceTimersByTimeAsync(4000));
    expect(screen.getByText(/Left for a recruiter after/)).toBeDefined();
  } finally {
    vi.useRealTimers();
  }
});

it("shows no sign-off form on an evaluation's copy, even one waiting for a sign-off", async () => {
  stubFetch({
    ...routes(
      application({
        copy_of: "APP-5001",
        status: "waiting_for_sign_off",
        screen: makeScreen({ decision: "reject", requires_sign_off: true }),
      }),
    ),
    "GET /recruiters": recruiters,
  });
  render(<ApplicationPage id="APP-5001" />);
  expect(await screen.findByText(/meets the bar on C1/)).toBeDefined();
  expect(screen.queryByText("Sign off this rejection")).toBeNull();
  expect(screen.queryByRole("button", { name: "Sign off" })).toBeNull();
});
