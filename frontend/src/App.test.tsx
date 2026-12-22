import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const statusText = () => screen.getByRole("status").textContent;

test("shows ready once the backend answers", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}")));
  render(<App />);
  await advance(0);
  expect(statusText()).toContain("ready");
});

test("shows waking up on failure, then recovers", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response("", { status: 503 }))
    .mockResolvedValue(new Response("{}"));
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  await advance(0);
  expect(statusText()).toContain("waking up");
  await advance(3000);
  expect(statusText()).toContain("ready");
});

test("shows waking up while the first request hangs", async () => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
  render(<App />);
  expect(statusText()).toContain("Connecting");
  await advance(3000);
  expect(statusText()).toContain("waking up");
});
