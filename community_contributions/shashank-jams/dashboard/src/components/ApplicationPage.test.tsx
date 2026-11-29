import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { application, screen as makeScreen, stubFetch } from "../test-data";
import { ApplicationPage } from "./ApplicationPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const history = [
  {
    application_id: "APP-4001",
    requisition_id: "REQ-0",
    title: "Backend Engineer",
    applied_on: "2025-06-01",
    stage_reached: "screen",
    outcome: "rejected",
    reason_code: "K1",
  },
];

function routes(app = application()) {
  return {
    "GET /applications/APP-5001": app,
    "GET /applications/APP-5001/history": history,
    "GET /applications/APP-5001/steps": [],
  };
}

it("shows an unscreened application with its material and no screen", async () => {
  stubFetch(routes());
  render(<ApplicationPage id="APP-5001" />);
  expect(await screen.findByText(/Built LLM apps/)).toBeDefined();
  expect(screen.getByText("SQ1")).toBeDefined();
  expect(screen.getByText("I would like to join.")).toBeDefined();
  expect(screen.getByRole("link", { name: "github" })).toBeDefined();
  expect(await screen.findByText(/Backend Engineer/)).toBeDefined();
  expect(screen.getByText("Not screened yet")).toBeDefined();
});

it("shows the screen of a screened application", async () => {
  stubFetch(routes(application({ status: "decided", screen: makeScreen() })));
  render(<ApplicationPage id="APP-5001" />);
  expect(await screen.findByText("72.4")).toBeDefined();
  expect(screen.getAllByTestId("rating")).toHaveLength(8);
});

it("shows the error for a missing application", async () => {
  stubFetch({});
  render(<ApplicationPage id="APP-9999" />);
  expect((await screen.findByRole("alert")).textContent).toContain("No route");
});

it("links only http and https URLs and shows the rest as plain text", async () => {
  stubFetch(
    routes(
      application({
        links: [
          { type: "github", url: "https://example.com/gh" },
          { type: "site", url: "javascript:alert(1)" },
        ],
      }),
    ),
  );
  render(<ApplicationPage id="APP-5001" />);
  const link = await screen.findByRole("link", { name: "github" });
  expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  expect(screen.queryByRole("link", { name: "site" })).toBeNull();
  expect(screen.getByText(/javascript:alert\(1\)/)).toBeDefined();
});
