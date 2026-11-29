import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  application,
  errorResponse,
  screen as makeScreen,
  stubFetch,
} from "../test-data";
import { ReleasePanel } from "./ReleasePanel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const decided = application({
  status: "decided",
  screen: makeScreen({ decision: "approve" }),
});

it("offers release for a decided approve", () => {
  render(<ReleasePanel application={decided} onChange={vi.fn()} />);
  expect(
    screen.getByRole("button", { name: "Release decision" }),
  ).toBeDefined();
});

it("offers nothing for a hold, a pending rejection or an unscreened application", () => {
  const holds = application({
    status: "decided",
    screen: makeScreen({ decision: "hold" }),
  });
  const pending = application({
    status: "waiting_for_sign_off",
    screen: makeScreen({ decision: "reject" }),
  });
  for (const a of [holds, pending, application()]) {
    const { container } = render(
      <ReleasePanel application={a} onChange={vi.fn()} />,
    );
    expect(container.textContent).toBe("");
    cleanup();
  }
});

it("shows the release time once released, with no button", () => {
  render(
    <ReleasePanel
      application={{ ...decided, released_at: "2026-11-05T10:00:00+00:00" }}
      onChange={vi.fn()}
    />,
  );
  expect(screen.getByText(/Released/)).toBeDefined();
  expect(screen.queryByRole("button")).toBeNull();
});

it("releases and hands back the application, or shows the refusal", async () => {
  const released = { ...decided, released_at: "2026-11-05T10:00:00+00:00" };
  const onChange = vi.fn();
  stubFetch({ "POST /applications/APP-5001/release": released });
  render(<ReleasePanel application={decided} onChange={onChange} />);
  fireEvent.click(screen.getByRole("button", { name: "Release decision" }));
  await vi.waitFor(() => {
    expect(onChange).toHaveBeenCalledWith(released);
  });
  cleanup();
  stubFetch({
    "POST /applications/APP-5001/release": errorResponse(
      409,
      "Released already",
    ),
  });
  render(<ReleasePanel application={decided} onChange={onChange} />);
  fireEvent.click(screen.getByRole("button", { name: "Release decision" }));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "Released already",
  );
});
