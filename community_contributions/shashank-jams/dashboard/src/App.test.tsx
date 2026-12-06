import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { application, stubFetch, summary } from "./test-data";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

it("shows that the backend is up, with the queue on the home route", async () => {
  stubFetch({
    "GET /health": {},
    "GET /applications": [summary()],
    "GET /runs/latest": null,
  });
  render(<App />);
  expect(await screen.findByText("Backend: up")).toBeDefined();
  expect(await screen.findByRole("link", { name: "APP-5001" })).toBeDefined();
});

it("shows that the backend is down", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<App />);
  expect(await screen.findByText("Backend: down")).toBeDefined();
});

it("opens an application from the hash", async () => {
  window.location.hash = "#/applications/APP-5001";
  stubFetch({
    "GET /health": {},
    "GET /applications/APP-5001": application(),
    "GET /applications/APP-5001/history": [],
    "GET /applications/APP-5001/steps": [],
  });
  render(<App />);
  expect(await screen.findByText(/Built LLM apps/)).toBeDefined();
});

it("opens the instructions from the hash", async () => {
  window.location.hash = "#/instructions";
  stubFetch({
    "GET /health": {},
    "GET /instructions": { queue: "Be quick.", screen: "Be fair." },
  });
  render(<App />);
  expect(await screen.findByText("Be fair.")).toBeDefined();
});
