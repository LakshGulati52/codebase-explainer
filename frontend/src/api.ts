/** Everything the pages ask the server for. */

export interface Account {
  id: number;
  email: string;
}

export interface RepositorySummary {
  id: number;
  owner: string;
  name: string;
  commit_sha: string;
}

export interface Repository extends RepositorySummary {
  status: "pending" | "indexing" | "ready" | "failed";
  error: string | null;
  files: number;
  chunks: number;
  embedded_chunks: number;
  skipped_files: number;
}

export interface Citation {
  number: number;
  path: string;
  symbol: string | null;
  start_line: number;
  end_line: number;
}

export interface Message {
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
}

export interface ChatSummary {
  id: number;
  title: string;
  owner: string;
  name: string;
}

export interface Chat extends ChatSummary {
  repository_id: number;
  messages: Message[];
}

export type AnswerEvent =
  | { type: "start"; search_mode: "hybrid" | "keyword" }
  | { type: "text"; text: string }
  | ({ type: "citation" } & Citation)
  | { type: "done"; citations: number; chat_id: number | null }
  | { type: "error"; message: string };

/** The message is written for the reader. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Sent when the server says the login has ended, so the app can show the login page. */
export const LOGGED_OUT = "logged-out";

// Free hosting puts the server to sleep after 15 quiet minutes, even with this page open.
const MAYBE_ASLEEP_MS = 10 * 60_000;
const WAKE_LIMIT_MS = 90_000;
const RETRY_MS = 3000;
let lastReply = Date.now();

async function send(method: string, path: string, body?: unknown, signal?: AbortSignal) {
  // Repeating a read is harmless. Repeating a question or a sign-up is not, so
  // those are sent once, after a harmless read has woken the server.
  const canRepeat = method === "GET";
  if (!canRepeat && Date.now() - lastReply > MAYBE_ASLEEP_MS) {
    await send("GET", "/health", undefined, signal);
  }
  const giveUpAt = Date.now() + WAKE_LIMIT_MS;
  while (true) {
    let response: Response;
    try {
      response = await fetch(`/api${path}`, {
        method,
        signal,
        headers: body === undefined ? {} : { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      throw new ApiError("Can't reach the server. Check your connection and try again.", 0);
    }
    const reply = response.ok ? null : await response.json().catch(() => null);
    // Our own errors are JSON. The hosting company's "not running" page is not.
    if ([502, 503, 504].includes(response.status) && reply === null) {
      if (canRepeat && Date.now() < giveUpAt) {
        await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
        continue;
      }
      throw new ApiError("The server is waking up. Try again in a minute.", response.status);
    }
    lastReply = Date.now();
    if (response.ok) return response;
    if (response.status === 401 && !path.startsWith("/auth/")) {
      window.dispatchEvent(new Event(LOGGED_OUT));
    }
    // For a rejected form, 'detail' is a list for programmers, not a sentence.
    const detail = typeof reply?.detail === "string" ? reply.detail : null;
    throw new ApiError(detail ?? "Something went wrong. Please try again.", response.status);
  }
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await send("GET", path, undefined, signal)).json();
}

export const api = {
  me: (signal?: AbortSignal) => get<Account>("/auth/me", signal),
  signUp: async (email: string, password: string): Promise<Account> =>
    (await send("POST", "/auth/signup", { email, password })).json(),
  logIn: async (email: string, password: string): Promise<Account> =>
    (await send("POST", "/auth/login", { email, password })).json(),
  logOut: () => send("POST", "/auth/logout"),

  repositories: (signal?: AbortSignal) => get<RepositorySummary[]>("/repositories", signal),
  repository: (id: number, signal?: AbortSignal) => get<Repository>(`/repositories/${id}`, signal),
  addRepository: async (url: string): Promise<Repository> =>
    (await send("POST", "/repositories", { url })).json(),
  file: (id: number, path: string, signal?: AbortSignal) =>
    get<{ content: string }>(`/repositories/${id}/file?${new URLSearchParams({ path })}`, signal),

  chats: (signal?: AbortSignal) => get<ChatSummary[]>("/chats", signal),
  chat: (id: number, signal?: AbortSignal) => get<Chat>(`/chats/${id}`, signal),
  deleteChat: (id: number) => send("DELETE", `/chats/${id}`),
};

/** Asks a question and yields the answer's events as they arrive. */
export async function* ask(
  repositoryId: number,
  question: string,
  chatId: number | null,
  signal: AbortSignal,
): AsyncGenerator<AnswerEvent> {
  const body = { question, chat_id: chatId };
  const response = await send("POST", `/repositories/${repositoryId}/ask`, body, signal);
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let waiting = "";
  let finished = false;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      // One network packet can hold several events, or half of one.
      const parts = (waiting + value).split("\n\n");
      waiting = parts.pop()!;
      for (const part of parts) {
        const event = JSON.parse(part.replace(/^data: /, "")) as AnswerEvent;
        finished ||= event.type === "done" || event.type === "error";
        yield event;
      }
    }
  } catch (error) {
    if (signal.aborted) throw error;
  }
  if (!finished) yield { type: "error", message: "The connection was lost. Please ask again." };
}
