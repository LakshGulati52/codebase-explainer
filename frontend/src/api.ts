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

async function send(method: string, path: string, body?: unknown, signal?: AbortSignal) {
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
  if (response.ok) return response;
  const reply = await response.json().catch(() => null);
  if (response.status === 401 && !path.startsWith("/auth/")) {
    window.dispatchEvent(new Event(LOGGED_OUT));
  }
  // For a rejected form, 'detail' is a list for programmers, not a sentence.
  const detail = typeof reply?.detail === "string" ? reply.detail : null;
  throw new ApiError(detail ?? "Something went wrong. Please try again.", response.status);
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
