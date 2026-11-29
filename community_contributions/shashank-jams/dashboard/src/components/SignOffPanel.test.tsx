import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  application,
  errorResponse,
  recruiters,
  screen as makeScreen,
  stubFetch,
} from "../test-data";
import { SignOffPanel } from "./SignOffPanel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const pending = application({
  status: "waiting_for_sign_off",
  screen: makeScreen({ decision: "reject", requires_sign_off: true }),
});

it("shows recruiters who can't sign off, but they can't be chosen", async () => {
  stubFetch({ "GET /recruiters": recruiters });
  render(<SignOffPanel application={pending} onChange={vi.fn()} />);
  const blocked = await screen.findByRole("radio", { name: /REC-03/ });
  expect((blocked as HTMLInputElement).disabled).toBe(true);
  const button = screen.getByRole("button", { name: "Sign off" });
  expect((button as HTMLButtonElement).disabled).toBe(true);
});

it("signs off as the chosen recruiter and hands back the application", async () => {
  const done = application({ status: "decided", screen: pending.screen });
  const onChange = vi.fn();
  const fetchStub = stubFetch({
    "GET /recruiters": recruiters,
    "POST /applications/APP-5001/sign-off": done,
  });
  render(<SignOffPanel application={pending} onChange={onChange} />);
  fireEvent.click(await screen.findByRole("radio", { name: /REC-01/ }));
  fireEvent.click(screen.getByRole("button", { name: "Sign off" }));
  await vi.waitFor(() => {
    expect(onChange).toHaveBeenCalledWith(done);
  });
  expect(fetchStub).toHaveBeenCalledWith(
    "/api/applications/APP-5001/sign-off",
    expect.objectContaining({
      body: JSON.stringify({ recruiter_id: "REC-01" }),
    }),
  );
});

it("shows the backend's message when sign-off is refused", async () => {
  stubFetch({
    "GET /recruiters": recruiters,
    "POST /applications/APP-5001/sign-off": errorResponse(
      403,
      "REC-01 can't sign off rejections",
    ),
  });
  const onChange = vi.fn();
  render(<SignOffPanel application={pending} onChange={onChange} />);
  fireEvent.click(await screen.findByRole("radio", { name: /REC-01/ }));
  fireEvent.click(screen.getByRole("button", { name: "Sign off" }));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "REC-01 can't sign off rejections",
  );
  expect(onChange).not.toHaveBeenCalled();
});
