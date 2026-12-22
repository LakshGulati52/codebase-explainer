import { useEffect, useState, type FormEvent } from "react";
import { api, type RepositorySummary } from "./api";
import { repositoryLink } from "./useRoute";

export function Home() {
  const [ready, setReady] = useState<RepositorySummary[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    // Only a shortcut: if it fails, pasting a link still works.
    api.repositories(controller.signal).then(setReady, () => {});
    return () => controller.abort();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const url = String(new FormData(event.currentTarget).get("url")).trim();
    setBusy(true);
    setError("");
    try {
      const repository = await api.addRepository(url);
      window.location.hash = repositoryLink(repository.id);
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="home">
      <h1>Which code do you want to understand?</h1>
      <form onSubmit={submit}>
        <label htmlFor="url">GitHub link</label>
        <div className="row">
          <input
            id="url"
            name="url"
            placeholder="https://github.com/pallets/itsdangerous"
            maxLength={300}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            required
          />
          <button className="primary" disabled={busy}>
            {busy ? "Checking…" : "Open"}
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
        <p className="quiet">Public repositories with Python or C++ code, up to 500 source files.</p>
      </form>
      {ready.length > 0 && (
        <section>
          <h2>Ready to ask about</h2>
          <ul className="ready">
            {ready.map((repository) => (
              <li key={repository.id}>
                <a href={repositoryLink(repository.id)}>
                  <strong>{repository.name}</strong>
                  <small>{repository.owner}</small>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
