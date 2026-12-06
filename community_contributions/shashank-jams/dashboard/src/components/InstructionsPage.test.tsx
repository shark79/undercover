import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { stubFetch } from "../test-data";
import { InstructionsPage } from "./InstructionsPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the agent's instructions with nothing to edit", async () => {
  stubFetch({
    "GET /instructions": {
      queue: "Work the queue in order.",
      screen: "Screen one application at a time.",
    },
  });
  render(<InstructionsPage />);
  expect(
    await screen.findByText("Screen one application at a time."),
  ).toBeDefined();
  expect(screen.getByText("Work the queue in order.")).toBeDefined();
  expect(screen.getByText("Running the queue")).toBeDefined();
  expect(screen.getByText("Screening an application")).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

it("shows the error when the instructions can't load", async () => {
  stubFetch({});
  render(<InstructionsPage />);
  expect(await screen.findByRole("alert")).toBeDefined();
});
