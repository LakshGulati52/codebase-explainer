import { useServerStatus, type ServerStatus } from "./useServerStatus";

const LABELS: Record<ServerStatus, string> = {
  checking: "Connecting to the server…",
  waking: "The server is waking up. This can take about a minute.",
  ready: "Server and database are ready.",
};

export function App() {
  const status = useServerStatus();
  return (
    <main>
      <h1>Codebase Explainer</h1>
      <p>Ask questions about a public GitHub repository and get answers that cite the exact lines.</p>
      <p role="status" className={`status ${status}`}>
        {LABELS[status]}
      </p>
    </main>
  );
}
