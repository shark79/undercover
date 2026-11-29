import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { step } from "../test-data";
import { StepsPanel } from "./StepsPanel";

afterEach(cleanup);

it("lists each step in order with its kind and detail", () => {
  render(
    <StepsPanel
      steps={[
        step(1, "tool_call", "get_screening_input"),
        step(2, "tool_result", "Resume and answers"),
        step(3, "error", "No screen was submitted"),
      ]}
    />,
  );
  const items = screen.getAllByRole("listitem");
  expect(items.map((i) => i.textContent)).toEqual([
    expect.stringContaining("get_screening_input"),
    expect.stringContaining("Resume and answers"),
    expect.stringContaining("No screen was submitted"),
  ]);
  expect(items[0]?.textContent).toContain("Tool call");
});

it("says when there are no steps", () => {
  render(<StepsPanel steps={[]} />);
  expect(screen.getByText("No steps yet")).toBeDefined();
});
