import { vi } from "vitest";
import type { Citation } from "./api";

type Reply = unknown | ((body: unknown) => Response | Promise<Response>);

/** Stands in for the server. Keys look like "GET /chats"; anything else gets a 404. */
export function fakeServer(replies: Record<string, Reply>) {
  const requests: { key: string; body: unknown }[] = [];
  const all: Record<string, Reply> = { "GET /health/ready": {}, ...replies };
  vi.stubGlobal("fetch", async (url: string, options: RequestInit = {}) => {
    const key = `${options.method ?? "GET"} ${url.replace(/^\/api/, "")}`;
    const body = options.body ? JSON.parse(String(options.body)) : undefined;
    requests.push({ key, body });
    const reply = all[key];
    if (reply === undefined) return json({ detail: "Not found" }, 404);
    return typeof reply === "function" ? reply(body) : json(reply);
  });
  return { requests, all };
}

export const json = (data: unknown, status = 200) =>
  status === 204 ? new Response(null, { status }) : new Response(JSON.stringify(data), { status });

/** An answer, cut into network packets of the given size. */
export function stream(events: object[], size = 1000): Response {
  const bytes = new TextEncoder().encode(
    events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(""),
  );
  return new Response(
    new ReadableStream({
      start(controller) {
        for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
        controller.close();
      },
    }),
  );
}

export const CITATION: Citation = {
  number: 1,
  path: "src/a b.py",
  symbol: "login",
  start_line: 2,
  end_line: 3,
};

export const REPOSITORY = {
  id: 7,
  owner: "octo",
  name: "demo",
  commit_sha: "abcdef1234567",
  status: "ready",
  error: null,
  files: 1,
  chunks: 10,
  embedded_chunks: 10,
  skipped_files: 0,
};
