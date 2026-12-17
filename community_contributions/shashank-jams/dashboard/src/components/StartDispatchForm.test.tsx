import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { errorResponse, stubFetch } from "../test-data";
import { StartDispatchForm } from "./StartDispatchForm";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function start(value?: string) {
  const onStarted = vi.fn();
  render(<StartDispatchForm onStarted={onStarted} />);
  const input = screen.getByLabelText("At once");
  if (value !== undefined) fireEvent.change(input, { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Start dispatch" }));
  return { onStarted, input };
}

it("starts at 3 and sends it", async () => {
  const fetchStub = stubFetch({ "POST /dispatches": { at_once: 3 } });
  const { onStarted, input } = start();
  expect((input as HTMLInputElement).value).toBe("3");
  await vi.waitFor(() => {
    expect(onStarted).toHaveBeenCalledOnce();
  });
  const [url, init] = fetchStub.mock.calls[0] as [string, RequestInit];
  expect(url).toBe("/api/dispatches");
  expect(init.body).toBe(JSON.stringify({ at_once: 3 }));
});

it.each(["1", "25"])("sends %s, the edge of the range", async (value) => {
  const fetchStub = stubFetch({ "POST /dispatches": { at_once: 1 } });
  const { onStarted } = start(value);
  await vi.waitFor(() => {
    expect(onStarted).toHaveBeenCalledOnce();
  });
  const [, init] = fetchStub.mock.calls[0] as [string, RequestInit];
  expect(init.body).toBe(JSON.stringify({ at_once: Number(value) }));
});

it.each(["0", "26", "2.5", ""])(
  "sends %j as typed and shows the backend's refusal",
  async (value) => {
    const refusal = "N must be a whole number from 1 to 25.";
    const fetchStub = stubFetch({
      "POST /dispatches": errorResponse(422, refusal),
    });
    const { onStarted } = start(value);
    expect((await screen.findByRole("alert")).textContent).toBe(refusal);
    expect(fetchStub).toHaveBeenCalledOnce();
    expect(onStarted).not.toHaveBeenCalled();
  },
);

it.each([
  [409, "A dispatch is already running"],
  [503, "The agent's service isn't running"],
])("shows the %i message", async (status, detail) => {
  stubFetch({ "POST /dispatches": errorResponse(status, detail) });
  const { onStarted } = start();
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(onStarted).not.toHaveBeenCalled();
});

it("clears an earlier message when the next start goes through", async () => {
  stubFetch({ "POST /dispatches": errorResponse(503, "Down") });
  const { onStarted } = start("0");
  expect(await screen.findByRole("alert")).toBeDefined();
  stubFetch({ "POST /dispatches": { at_once: 4 } });
  fireEvent.change(screen.getByLabelText("At once"), {
    target: { value: "4" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Start dispatch" }));
  await vi.waitFor(() => {
    expect(onStarted).toHaveBeenCalledOnce();
  });
  expect(screen.queryByRole("alert")).toBeNull();
});
