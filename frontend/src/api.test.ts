import { afterEach, expect, test, vi } from "vitest";
import { ask } from "./api";
import { fakeServer, stream } from "./testing";

afterEach(() => vi.unstubAllGlobals());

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
