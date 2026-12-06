import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { DecisionBadge, StatusBadge } from "./StatusBadge";

afterEach(cleanup);

it("labels each status in plain words", () => {
  render(<StatusBadge status="waiting_for_sign_off" />);
  expect(screen.getByText("Waiting for sign-off")).toBeDefined();
});

it("labels an application left for a recruiter", () => {
  render(<StatusBadge status="left_for_recruiter" />);
  expect(screen.getByText("Left for a recruiter").className).toContain(
    "status-left_for_recruiter",
  );
});

it("labels a decision and marks it with its own color class", () => {
  render(<DecisionBadge decision="reject" />);
  expect(screen.getByText("Reject").className).toContain("reject");
});
