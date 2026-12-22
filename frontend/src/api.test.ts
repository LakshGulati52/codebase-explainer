import { afterEach, expect, test, vi } from "vitest";
import { api, ask } from "./api";
import { fakeServer, json, stream } from "./testing";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function collect(response: Response) {
  fakeServer({ "POST /repositories/7/ask": () => response });
  const events = [];
  for await (const event of ask(7, "q", null, new AbortController().signal)) events.push(event);
  return events;
}

const EVENTS = [
  { type: "start", search_mode: "hybrid" },
  { type: "text", text: "नमस्ते 🔑\n\ndata: not an event" },
  { type: "done", citations: 0, chat_id: 1 },
];

test.each([1, 2, 3, 7, 1000])("reads events from packets of %i bytes", async (size) => {
  expect(await collect(stream(EVENTS, size))).toEqual(EVENTS);
});

test("a stream that just stops is reported as an error", async () => {
  const events = await collect(stream(EVENTS.slice(0, 2)));
  expect(events.at(-1)).toMatchObject({ type: "error" });
});

test("a connection that breaks midway is reported as an error", async () => {
  const broken = new ReadableStream({ start: (c) => c.error(new TypeError("network")) });
  expect(await collect(new Response(broken))).toMatchObject([{ type: "error" }]);
});

/** What the hosting company answers while our server is asleep. */
const asleep = () => new Response("<html>502</html>", { status: 502 });

test("opening code waits for a sleeping server", async () => {
  vi.useFakeTimers();
  const key = "GET /repositories/7/file?path=a.py";
  let tries = 0;
  const { requests } = fakeServer({ [key]: () => (++tries < 3 ? asleep() : json({ content: "x" })) });
  const file = api.file(7, "a.py");
  await vi.advanceTimersByTimeAsync(6000);
  expect(await file).toEqual({ content: "x" });
  expect(requests).toHaveLength(3);
});

test("waiting for the server ends, with an explanation", async () => {
  vi.useFakeTimers();
  fakeServer({ "GET /chats": asleep });
  const failure = expect(api.chats()).rejects.toThrow("waking up");
  await vi.advanceTimersByTimeAsync(100_000);
  await failure;
});

test("leaving the page stops the retries", async () => {
  vi.useFakeTimers();
  const controller = new AbortController();
  let tries = 0;
  vi.stubGlobal("fetch", async (_: string, { signal }: RequestInit) => {
    signal?.throwIfAborted();
    tries++;
    return asleep();
  });
  const failure = expect(api.chats(controller.signal)).rejects.toThrow();
  await vi.advanceTimersByTimeAsync(0);
  controller.abort();
  await vi.advanceTimersByTimeAsync(100_000);
  await failure;
  expect(tries).toBe(1);
});

test("a change is never sent twice", async () => {
  const { requests } = fakeServer({ "POST /auth/signup": asleep });
  await expect(api.signUp("a@example.com", "secret")).rejects.toThrow("waking up");
  expect(requests.map((request) => request.key)).toEqual(["POST /auth/signup"]);
});

test("after a long break, the server is woken before a change is sent", async () => {
  vi.useFakeTimers();
  let tries = 0;
  const { requests } = fakeServer({
    "GET /health": () => (++tries < 2 ? asleep() : json({})),
    "POST /auth/login": { id: 1, email: "a@example.com" },
  });
  await api.logIn("a@example.com", "secret");
  vi.setSystemTime(Date.now() + 20 * 60_000);
  const login = api.logIn("a@example.com", "secret");
  await vi.advanceTimersByTimeAsync(3000);
  await login;
  expect(requests.map((request) => request.key)).toEqual([
    "POST /auth/login",
    "GET /health",
    "GET /health",
    "POST /auth/login",
  ]);
});

test("our own 503 is shown at once", async () => {
  const { requests } = fakeServer({ "GET /chats": () => json({ detail: "Too busy." }, 503) });
  await expect(api.chats()).rejects.toThrow("Too busy.");
  expect(requests).toHaveLength(1);
});
