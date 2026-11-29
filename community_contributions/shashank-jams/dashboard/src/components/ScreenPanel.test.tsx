import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { screen as makeScreen } from "../test-data";
import { ScreenPanel } from "./ScreenPanel";

afterEach(cleanup);

it("shows four knock-outs, eight ratings, the score and the rationale", () => {
  render(<ScreenPanel screen={makeScreen()} />);
  expect(screen.getAllByTestId("knockout")).toHaveLength(4);
  expect(screen.getAllByTestId("rating")).toHaveLength(8);
  expect(screen.getByText("72.4")).toBeDefined();
  expect(screen.getByText(/meets the bar on C1 and C3/)).toBeDefined();
  expect(screen.getByText("Evidence for C5")).toBeDefined();
});

it("lists hold reasons for a hold", () => {
  render(
    <ScreenPanel
      screen={makeScreen({ decision: "hold", hold_reasons: ["SQ2 is blank"] })}
    />,
  );
  expect(screen.getByText("SQ2 is blank")).toBeDefined();
});
