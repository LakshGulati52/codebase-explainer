import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";
import { CITATION, fakeServer, json, REPOSITORY, stream } from "./testing";

const ACCOUNT = { id: 1, email: "a@example.com" };
const CHAT = { id: 5, title: "How do I log in?", owner: "octo", name: "demo" };
const LOGGED_IN = {
  "GET /auth/me": ACCOUNT,
  "GET /chats": [],
  "GET /repositories": [REPOSITORY],
  "GET /repositories/7": REPOSITORY,
};
const ANSWER = [
  { type: "start", search_mode: "hybrid" },
  { type: "citation", ...CITATION },
  { type: "text", text: "It checks the password [[cite:1]]." },
  { type: "done", citations: 1, chat_id: 5 },
];

beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function start(replies: Record<string, unknown>, hash = "") {
  window.history.replaceState(null, "", `/${hash}`);
  const server = fakeServer(replies);
  render(<App />);
  return server;
}

const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

async function askQuestion(question: string) {
  await waitFor(() => expect(screen.getByLabelText<HTMLTextAreaElement>("Your question").disabled).toBe(false));
  type("Your question", question);
  fireEvent.keyDown(screen.getByLabelText("Your question"), { key: "Enter" });
}

test("shows waking up on failure, then recovers", async () => {
  vi.useFakeTimers();
  const { all } = start({ "GET /health/ready": () => json({}, 503) });
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(screen.getByRole("status").textContent).toContain("waking up");
  all["GET /health/ready"] = {};
  all["GET /auth/me"] = () => json({ detail: "Please log in." }, 401);
  await act(() => vi.advanceTimersByTimeAsync(3000));
  expect(screen.getByRole("heading", { name: "Log in" })).toBeTruthy();
});

test("shows waking up while the first request hangs", async () => {
  vi.useFakeTimers();
  start({ "GET /health/ready": () => new Promise(() => {}) });
  expect(screen.getByRole("status").textContent).toContain("Connecting");
  await act(() => vi.advanceTimersByTimeAsync(3000));
  expect(screen.getByRole("status").textContent).toContain("waking up");
});

test("logging in: a wrong password is explained, the right one opens the app", async () => {
  const server = start({
    ...LOGGED_IN,
    "GET /auth/me": () => json({ detail: "Please log in." }, 401),
    "POST /auth/login": () => json({ detail: "Wrong email or password." }, 401),
  });
  await screen.findByRole("heading", { name: "Log in" });
  type("Email", "a@example.com");
  type("Password", "long enough");
  click("Log in");
  expect((await screen.findByRole("alert")).textContent).toBe("Wrong email or password.");
  server.all["POST /auth/login"] = ACCOUNT;
  click("Log in");
  await screen.findByText("a@example.com");
});

test("signing up uses the other route", async () => {
  const server = start({
    ...LOGGED_IN,
    "GET /auth/me": () => json({}, 401),
    "POST /auth/signup": () => json(ACCOUNT, 201),
  });
  await screen.findByRole("heading", { name: "Log in" });
  click("Create an account");
  type("Email", "a@example.com");
  type("Password", "long enough");
  click("Create account");
  await screen.findByText("a@example.com");
  expect(server.requests.some(({ key }) => key === "POST /auth/signup")).toBe(true);
});

test("adding a repository shows progress, then lets you ask", async () => {
  const server = start({
    ...LOGGED_IN,
    "POST /repositories": () => json({ ...REPOSITORY, status: "pending" }, 202),
    "GET /repositories/7": { ...REPOSITORY, status: "indexing", embedded_chunks: 4 },
  });
  await screen.findByLabelText("GitHub link");
  type("GitHub link", "https://github.com/octo/demo");
  click("Open");
  await screen.findByText(/4 of 10 pieces/);
  expect(screen.getByLabelText<HTMLTextAreaElement>("Your question").disabled).toBe(true);
  server.all["GET /repositories/7"] = REPOSITORY;
  await screen.findByText(/Ready\. Ask anything/, {}, { timeout: 4000 });
});

test("a refused link is explained", async () => {
  start({ ...LOGGED_IN, "POST /repositories": () => json({ detail: "No Python code." }, 422) });
  await screen.findByLabelText("GitHub link");
  type("GitHub link", "https://github.com/octo/demo");
  click("Open");
  expect((await screen.findByRole("alert")).textContent).toBe("No Python code.");
});

test("failed indexing can be tried again", async () => {
  const failed = { ...REPOSITORY, status: "failed", error: "Daily limit reached." };
  const server = start({ ...LOGGED_IN, "GET /repositories/7": failed }, "#/repositories/7");
  await screen.findByText("Daily limit reached.");
  server.all["GET /repositories/7"] = REPOSITORY;
  server.all["POST /repositories"] = { ...REPOSITORY, status: "pending" };
  click("Try again");
  await screen.findByText(/Ready\. Ask anything/);
});

test("ask, open the cited code, ask a follow-up in the same chat", async () => {
  const server = start(
    {
      ...LOGGED_IN,
      "POST /repositories/7/ask": () => stream(ANSWER, 5),
      "GET /repositories/7/file?path=src%2Fa+b.py": { content: "one\ntwo\nthree\nfour" },
    },
    "#/repositories/7",
  );
  await askQuestion("How do I log in?");
  const [marker] = await screen.findAllByRole("button", { name: /^Source 1/ });
  await waitFor(() => expect(window.location.hash).toBe("#/chats/5"));
  expect(server.requests.filter(({ key }) => key === "GET /chats")).toHaveLength(2);

  fireEvent.click(marker);
  const panel = await screen.findByRole("complementary", { name: "Cited code" });
  await within(panel).findByText("two");
  const cited = [...panel.querySelectorAll(".cited")].map((line) => line.textContent);
  expect(cited).toEqual(["2two\n", "3three\n"]);
  expect(within(panel).getByRole("link").getAttribute("href")).toBe(
    "https://github.com/octo/demo/blob/abcdef1234567/src/a%20b.py#L2-L3",
  );
  fireEvent.keyDown(panel, { key: "Escape" });
  expect(screen.queryByRole("complementary")).toBeNull();

  await askQuestion("Why?");
  await waitFor(() => expect(screen.getAllByText(/It checks the password/)).toHaveLength(2));
  expect(server.requests.at(-2)).toEqual({
    key: "POST /repositories/7/ask",
    body: { question: "Why?", chat_id: 5 },
  });
});

test("a failed answer is marked incomplete and can be asked again", async () => {
  const cut = [ANSWER[0], { type: "text", text: "Half" }, { type: "error", message: "Cut off." }];
  const server = start(
    { ...LOGGED_IN, "POST /repositories/7/ask": () => stream(cut) },
    "#/repositories/7",
  );
  await askQuestion("How?");
  expect((await screen.findByRole("alert")).textContent).toContain("incomplete. Cut off.");
  server.all["POST /repositories/7/ask"] = () => stream(ANSWER);
  click("Ask again");
  await screen.findByText(/It checks the password/);
  expect(screen.queryByText("Half")).toBeNull();
  expect(screen.getAllByText("How?")).toHaveLength(1);
});

test("says so when only keyword search was available", async () => {
  const events = [{ type: "start", search_mode: "keyword" }, ...ANSWER.slice(1)];
  start({ ...LOGGED_IN, "POST /repositories/7/ask": () => stream(events) }, "#/repositories/7");
  await askQuestion("How?");
  await screen.findByText(/matching words only/);
});

test("opens a saved chat, then deletes it", async () => {
  vi.stubGlobal("confirm", () => true);
  const messages = [
    { role: "user", content: "How do I log in?", citations: [] },
    { role: "assistant", content: "Like this [[cite:1]]", citations: [CITATION] },
  ];
  const server = start(
    {
      ...LOGGED_IN,
      "GET /chats": [CHAT],
      "GET /chats/5": { ...CHAT, repository_id: 7, messages },
      "DELETE /chats/5": () => json(null, 204),
    },
    "#/chats/5",
  );
  await screen.findByText(/Like this/);
  await screen.findByText("octo/demo", { selector: "h1" });
  expect(screen.getByRole("link", { name: /How do I log in/ }).getAttribute("aria-current")).toBe("page");
  server.all["GET /chats"] = [];
  click(/^Delete chat/);
  await screen.findByLabelText("GitHub link");
  await screen.findByText("Saved chats appear here.");
});

test("an expired login returns to the login page", async () => {
  start(
    { ...LOGGED_IN, "POST /repositories/7/ask": () => json({ detail: "Please log in." }, 401) },
    "#/repositories/7",
  );
  await askQuestion("How?");
  await screen.findByRole("heading", { name: "Log in" });
});
