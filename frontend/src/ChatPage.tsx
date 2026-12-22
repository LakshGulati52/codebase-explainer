import { useEffect, useRef, useState, type FormEvent } from "react";
import { Answer } from "./Answer";
import { api, ask, type Citation, type Message, type Repository } from "./api";
import { CodePanel } from "./CodePanel";
import { chatLink } from "./useRoute";

const POLL_MS = 2500;
const MAX_QUESTION = 500;
const IDEAS = ["Where does this code start running?", "How are errors handled?", "What do the tests cover?"];

/** The question being answered. It joins the saved messages only once it is complete. */
interface Pending {
  question: string;
  text: string;
  citations: Citation[];
  keywordsOnly: boolean;
  error: string;
}

interface Props {
  repositoryId: number | null;
  chatId: number | null;
  onSaved: (chatId: number) => void;
}

export function ChatPage({ repositoryId: startingRepository, chatId: startingChat, onSaved }: Props) {
  const [repositoryId, setRepositoryId] = useState(startingRepository);
  const [chatId, setChatId] = useState(startingChat);
  const [repository, setRepository] = useState<Repository | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [pending, setPending] = useState<Pending | null>(null);
  const [draft, setDraft] = useState("");
  const [notice, setNotice] = useState("");
  const [loadError, setLoadError] = useState("");
  const [open, setOpen] = useState<Citation | null>(null);
  const answering = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const following = useRef(true);

  const busy = pending !== null && !pending.error;

  // Leaving the page stops the answer.
  useEffect(() => () => answering.current?.abort(), []);

  useEffect(() => {
    if (startingChat === null) return;
    const controller = new AbortController();
    api.chat(startingChat, controller.signal).then(
      (chat) => {
        setMessages(chat.messages);
        setRepositoryId(chat.repository_id);
      },
      (problem) => controller.signal.aborted || setLoadError(problem.message),
    );
    return () => controller.abort();
  }, [startingChat]);

  // Check on the repository until it is ready or has failed.
  const unfinished = repository === null || !["ready", "failed"].includes(repository.status);
  useEffect(() => {
    if (repositoryId === null || !unfinished) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const check = () =>
      api.repository(repositoryId, controller.signal).then(
        (latest) => {
          setLoadError("");
          setRepository(latest);
          timer = window.setTimeout(check, POLL_MS);
        },
        (problem) => {
          if (controller.signal.aborted) return;
          setLoadError(problem.message);
          // A lost connection may come back. A missing repository won't.
          if (problem.status !== 404) timer = window.setTimeout(check, POLL_MS * 2);
        },
      );
    void check();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [repositoryId, unfinished]);

  // Follow the answer down, unless the reader has scrolled up to read something.
  useEffect(() => {
    if (following.current) bottom.current?.scrollIntoView?.({ block: "end" });
  }, [messages, pending]);

  async function send(question: string) {
    if (repositoryId === null || busy || !question.trim()) return;
    const controller = new AbortController();
    answering.current = controller;
    following.current = true;
    let current: Pending = { question, text: "", citations: [], keywordsOnly: false, error: "" };
    const change = (update: Partial<Pending>) => setPending((current = { ...current, ...update }));
    change({});
    setDraft("");
    setNotice("");
    try {
      for await (const event of ask(repositoryId, question, chatId, controller.signal)) {
        if (event.type === "start") change({ keywordsOnly: event.search_mode === "keyword" });
        else if (event.type === "text") change({ text: current.text + event.text });
        else if (event.type === "citation") change({ citations: [...current.citations, event] });
        else if (event.type === "error") change({ error: event.message });
        else {
          const { text, citations } = current;
          setMessages((old) => [
            ...old,
            { role: "user", content: question, citations: [] },
            { role: "assistant", content: text, citations },
          ]);
          setPending(null);
          if (current.keywordsOnly) {
            setNotice("Search by meaning was unavailable, so this answer used matching words only.");
          }
          if (event.chat_id === null) {
            setNotice("This answer couldn't be saved. Copy it if you need it.");
          } else {
            setChatId(event.chat_id);
            // Changes the address without reloading what is already on screen.
            window.history.replaceState(null, "", chatLink(event.chat_id));
            onSaved(event.chat_id);
          }
        }
      }
    } catch (problem) {
      if (!controller.signal.aborted) change({ error: (problem as Error).message });
    }
  }

  async function retryIndexing() {
    if (!repository) return;
    try {
      const url = `https://github.com/${repository.owner}/${repository.name}`;
      const latest = await api.addRepository(url);
      setLoadError("");
      setRepositoryId(latest.id);
      setRepository(latest);
    } catch (problem) {
      setLoadError((problem as Error).message);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(draft);
  }

  const canAsk = repository?.status === "ready";
  const isEmpty = messages.length === 0 && pending === null;

  return (
    <div className={open ? "reading with-code" : "reading"}>
      <main className="chat">
        <div
          className="scroll"
          onScroll={({ currentTarget: box }) => {
            following.current = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
          }}
        >
          <div className="column">
            {repository && (
              <h1>
                {repository.owner}/{repository.name}
                <small>commit {repository.commit_sha.slice(0, 7)}</small>
              </h1>
            )}
            {loadError && <p role="alert">{loadError}</p>}
            {!repository && !loadError && <p role="status">Loading…</p>}
            {repository && !canAsk && <Progress repository={repository} onRetry={retryIndexing} />}
            {canAsk && isEmpty && (startingChat === null || chatId === null) && (
              <section className="ideas">
                <p>Ready. Ask anything about this code, or start with one of these.</p>
                {IDEAS.map((idea) => (
                  <button key={idea} onClick={() => send(idea)}>
                    {idea}
                  </button>
                ))}
              </section>
            )}
            {messages.map((message, index) =>
              message.role === "user" ? (
                <p key={index} className="question">
                  {message.content}
                </p>
              ) : (
                <Answer key={index} {...message} complete open={open} onOpen={setOpen} />
              ),
            )}
            {pending && (
              <>
                <p className="question">{pending.question}</p>
                {pending.text && (
                  <Answer
                    content={pending.text}
                    citations={pending.citations}
                    complete={false}
                    open={open}
                    onOpen={setOpen}
                  />
                )}
                {pending.error ? (
                  <div role="alert" className="failed">
                    <p>
                      {pending.text && "This answer is incomplete. "}
                      {pending.error}
                    </p>
                    <button onClick={() => send(pending.question)}>Ask again</button>
                  </div>
                ) : (
                  <p role="status" className="quiet">
                    {pending.text ? "Writing…" : "Searching the code…"}
                  </p>
                )}
              </>
            )}
            {notice && <p className="notice">{notice}</p>}
            <div ref={bottom} />
          </div>
        </div>
        <form className="ask" onSubmit={submit}>
          <label htmlFor="question" className="hidden">
            Your question
          </label>
          <textarea
            id="question"
            rows={2}
            value={draft}
            maxLength={MAX_QUESTION}
            disabled={!canAsk}
            placeholder={canAsk ? "Ask about this code" : "You can ask once the code is ready"}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              // isComposing: Enter also confirms a word in Hindi or Japanese keyboards.
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                submit(event);
              }
            }}
          />
          <button className="primary" disabled={!canAsk || busy || !draft.trim()}>
            Ask
          </button>
        </form>
      </main>
      {open && repository && (
        <CodePanel repository={repository} citation={open} onClose={() => setOpen(null)} />
      )}
    </div>
  );
}

function Progress({ repository, onRetry }: { repository: Repository; onRetry: () => void }) {
  if (repository.status === "failed") {
    return (
      <div role="alert" className="failed">
        <p>{repository.error ?? "Indexing failed."}</p>
        <button onClick={onRetry}>Try again</button>
      </div>
    );
  }
  const { chunks, embedded_chunks: done } = repository;
  return (
    <section className="progress">
      <p role="status">
        {chunks === 0
          ? "Downloading and splitting the code…"
          : `Learning what the code means: ${done} of ${chunks} pieces.`}
      </p>
      <progress max={chunks || undefined} value={chunks ? done : undefined} />
      <p className="quiet">
        Expect about a minute for every 100 pieces. You can leave this page; the work continues.
      </p>
    </section>
  );
}
