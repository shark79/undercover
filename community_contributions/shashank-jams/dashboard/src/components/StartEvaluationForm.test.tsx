import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { errorResponse, stubFetch } from "../test-data";
import { StartEvaluationForm } from "./StartEvaluationForm";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function start(change: Record<string, string> = {}) {
  const onStarted = vi.fn();
  render(<StartEvaluationForm onStarted={onStarted} />);
  for (const [label, value] of Object.entries(change))
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Start evaluation" }));
  return { onStarted };
}

const body = (fetchStub: ReturnType<typeof stubFetch>) =>
  (fetchStub.mock.calls[0] as [string, RequestInit])[1].body;

it("starts the evaluation set, whole, at 3", async () => {
  const fetchStub = stubFetch({
    "POST /evaluations": { at_once: 3, set: "evaluation", tiny: false },
  });
  const { onStarted } = start();
  await vi.waitFor(() => {
    expect(onStarted).toHaveBeenCalledOnce();
  });
  expect(fetchStub.mock.calls[0]?.[0]).toBe("/api/evaluations");
  expect(body(fetchStub)).toBe(
    JSON.stringify({ at_once: 3, set: "evaluation", tiny: false }),
  );
});

it("sends the held-out set, tiny, and N as typed", async () => {
  const fetchStub = stubFetch({
    "POST /evaluations": { at_once: 26, set: "held_out", tiny: true },
  });
  const { onStarted } = start({
    Set: "held_out",
    Size: "tiny",
    "At once": "26",
  });
  await vi.waitFor(() => {
    expect(onStarted).toHaveBeenCalledOnce();
  });
  expect(body(fetchStub)).toBe(
    JSON.stringify({ at_once: 26, set: "held_out", tiny: true }),
  );
});

it.each([
  [422, "N must be a whole number from 1 to 25."],
  [409, "A dispatch or an evaluation is already running"],
  [503, "The agent's service isn't running"],
])("shows the backend's %i message", async (status, detail) => {
  stubFetch({ "POST /evaluations": errorResponse(status, detail) });
  const { onStarted } = start({ "At once": "0" });
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(onStarted).not.toHaveBeenCalled();
});
