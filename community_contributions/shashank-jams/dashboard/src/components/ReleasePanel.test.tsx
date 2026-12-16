import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { application, screen as makeScreen } from "../test-data";
import { ReleasePanel } from "./ReleasePanel";

afterEach(cleanup);

const signOff = {
  recruiter_id: "REC-01",
  name: "Avery Chen",
  at: "2026-11-05T09:00:00+00:00",
};

it("never offers a release button", () => {
  const approve = application({
    status: "in_progress",
    screen: makeScreen({ decision: "approve" }),
  });
  render(<ReleasePanel application={approve} />);
  expect(screen.queryByRole("button")).toBeNull();
});

it("shows nothing before a release or a sign-off", () => {
  const pending = application({
    status: "waiting_for_sign_off",
    screen: makeScreen({ decision: "reject" }),
  });
  for (const a of [pending, application()]) {
    const { container } = render(<ReleasePanel application={a} />);
    expect(container.textContent).toBe("");
    cleanup();
  }
});

it("shows when a released approve was released", () => {
  render(
    <ReleasePanel
      application={application({
        status: "decided",
        screen: makeScreen({ decision: "approve" }),
        released_at: "2026-11-05T10:00:00+00:00",
      })}
    />,
  );
  expect(screen.getByText(/^Released /)).toBeDefined();
  expect(screen.queryByText(/Signed off/)).toBeNull();
});

it("shows who signed off a released rejection, and both times", () => {
  render(
    <ReleasePanel
      application={application({
        status: "decided",
        screen: makeScreen({ decision: "reject" }),
        sign_off: signOff,
        released_at: "2026-11-05T10:00:00+00:00",
      })}
    />,
  );
  expect(screen.getByText(/^Released /)).toBeDefined();
  expect(screen.getByText(/Signed off by REC-01 Avery Chen, /)).toBeDefined();
});

it("says the agent releases a signed-off rejection next", () => {
  render(
    <ReleasePanel
      application={application({
        status: "in_progress",
        screen: makeScreen({ decision: "reject" }),
        sign_off: signOff,
      })}
    />,
  );
  expect(
    screen.getByText(
      /Signed off by REC-01 Avery Chen, .*The agent releases it next\./,
    ),
  ).toBeDefined();
});
