import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { count } from "../test-data";
import { MonthsPanel } from "./MonthsPanel";

afterEach(cleanup);

it("shows the months, the threshold, the result and each role's line", () => {
  render(
    <MonthsPanel months={{ K1: count(), K2: count({ threshold: 12 }) }} />,
  );
  expect(screen.getAllByTestId("months")).toHaveLength(2);
  expect(screen.getByText("38 months, 36 needed")).toBeDefined();
  expect(screen.getByText("38 months, 12 needed")).toBeDefined();
  expect(screen.getAllByText("pass")).toHaveLength(2);
  expect(
    screen.getAllByText(
      "Engineer, Acme, 2023-01 to present: 38 months, adds 38",
    ),
  ).toHaveLength(2);
});

it("shows the range of an unclear knock-out, open when a date is missing", () => {
  const unclear = { months: null, result: "unclear" as const };
  render(
    <MonthsPanel
      months={{
        K1: count({ ...unclear, shortest: 30, longest: 42 }),
        K2: count({ ...unclear, shortest: 6, longest: null }),
      }}
    />,
  );
  expect(screen.getByText("30 to 42 months, 36 needed")).toBeDefined();
  expect(
    screen.getByText("at least 6 months, a start date missing, 36 needed"),
  ).toBeDefined();
  expect(screen.getAllByText("unclear")).toHaveLength(2);
});
