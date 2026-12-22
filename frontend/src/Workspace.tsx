import { useCallback, useEffect, useState } from "react";
import { api, type Account, type ChatSummary } from "./api";
import { ChatPage } from "./ChatPage";
import { Home } from "./Home";
import { chatLink, useRoute } from "./useRoute";

export function Workspace({ account, onLogOut }: { account: Account; onLogOut: () => void }) {
  const route = useRoute();
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [chatsError, setChatsError] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  // Set by the chat page, because a new chat gets its id only after the first answer.
  const [openChat, setOpenChat] = useState<number | null>(null);

  const loadChats = useCallback(() => {
    api.chats().then(
      (list) => {
        setChats(list);
        setChatsError("");
      },
      () => setChatsError("Your chats couldn't be loaded."),
    );
  }, []);
  useEffect(loadChats, [loadChats]);
  useEffect(() => {
    setMenuOpen(false);
    setOpenChat(route.page === "chat" ? route.id : null);
  }, [route]);

  const chatSaved = useCallback(
    (id: number) => {
      setOpenChat(id);
      loadChats();
    },
    [loadChats],
  );

  async function remove(chat: ChatSummary) {
    if (!window.confirm(`Delete "${chat.title}"? This can't be undone.`)) return;
    try {
      await api.deleteChat(chat.id);
    } catch (problem) {
      setChatsError((problem as Error).message);
      return;
    }
    if (openChat === chat.id) window.location.hash = "#/";
    loadChats();
  }

  async function logOut() {
    try {
      await api.logOut();
    } catch (problem) {
      // Staying on the page is honest: the session still works.
      setChatsError((problem as Error).message);
      return;
    }
    window.location.hash = "#/";
    onLogOut();
  }

  return (
    <div className="workspace">
      <header className="top">
        <button aria-expanded={menuOpen} aria-controls="menu" onClick={() => setMenuOpen(!menuOpen)}>
          Chats
        </button>
        <a href="#/">Codebase Explainer</a>
      </header>
      <nav id="menu" className={menuOpen ? "open" : ""} aria-label="Chats">
        <a className="brand" href="#/">
          Codebase Explainer
        </a>
        <a className="new" href="#/">
          Choose a repository
        </a>
        <h2>Your chats</h2>
        {chatsError && <p role="alert">{chatsError}</p>}
        {!chatsError && chats.length === 0 && <p className="quiet">Saved chats appear here.</p>}
        <ul>
          {chats.map((chat) => (
            <li key={chat.id}>
              <a href={chatLink(chat.id)} aria-current={openChat === chat.id ? "page" : undefined}>
                {chat.title}
                <small>
                  {chat.owner}/{chat.name}
                </small>
              </a>
              <button aria-label={`Delete chat: ${chat.title}`} onClick={() => remove(chat)}>
                ×
              </button>
            </li>
          ))}
        </ul>
        <div className="account">
          <span title={account.email}>{account.email}</span>
          <button className="link" onClick={logOut}>
            Log out
          </button>
        </div>
      </nav>
      {route.page === "home" ? (
        <Home />
      ) : (
        // A new key gives every visit a fresh page, with nothing left from the last one.
        <ChatPage
          key={route.visit}
          repositoryId={route.page === "repository" ? route.id : null}
          chatId={route.page === "chat" ? route.id : null}
          onSaved={chatSaved}
        />
      )}
    </div>
  );
}
