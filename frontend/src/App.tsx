import { useEffect, useState } from "react";
import { api, ApiError, LOGGED_OUT, type Account } from "./api";
import { Login } from "./Login";
import { useServerStatus } from "./useServerStatus";
import { Workspace } from "./Workspace";

export function App() {
  const server = useServerStatus();
  // undefined: not known yet. null: nobody is logged in.
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [error, setError] = useState("");

  useEffect(() => {
    if (server !== "ready") return;
    const controller = new AbortController();
    api.me(controller.signal).then(setAccount, (problem) => {
      if (controller.signal.aborted) return;
      if (problem instanceof ApiError && problem.status === 401) setAccount(null);
      else setError(problem.message);
    });
    return () => controller.abort();
  }, [server]);

  useEffect(() => {
    const logOut = () => setAccount(null);
    window.addEventListener(LOGGED_OUT, logOut);
    return () => window.removeEventListener(LOGGED_OUT, logOut);
  }, []);

  if (error) {
    return (
      <main className="waiting">
        <p role="alert">{error}</p>
        <button onClick={() => window.location.reload()}>Reload the page</button>
      </main>
    );
  }
  if (server !== "ready" || account === undefined) {
    return (
      <main className="waiting">
        <p role="status">
          {server === "waking"
            ? "The server is waking up. This can take about a minute."
            : "Connecting to the server…"}
        </p>
      </main>
    );
  }
  if (account === null) return <Login onLogIn={setAccount} />;
  return <Workspace account={account} onLogOut={() => setAccount(null)} />;
}
