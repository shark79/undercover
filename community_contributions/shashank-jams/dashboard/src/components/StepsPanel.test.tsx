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

it("shows a read step as Read with its section in words", () => {
  render(
    <StepsPanel
      steps={[
        step(1, "read", "rubric-3: Knock-outs"),
        step(2, "read", "job-description-3: Required"),
      ]}
    />,
  );
  const items = screen.getAllByRole("listitem");
  expect(items[0]?.textContent).toContain("Read");
  expect(items[0]?.textContent).toContain("Rubric 3. Knock-outs");
  expect(items[1]?.textContent).toContain("Job description 3. Required");
});

it("marks an error step so it shows in rose", () => {
  render(<StepsPanel steps={[step(1, "error", "The model timed out")]} />);
  expect(screen.getByRole("listitem").className).toContain("error");
});

it("shows a release step as a release", () => {
  render(<StepsPanel steps={[step(1, "release", "Released the approve")]} />);
  const item = screen.getByRole("listitem");
  expect(item.textContent).toContain("Release,");
  expect(item.textContent).toContain("Released the approve");
});
