import { useEffect, useRef, useState } from "react";
import { lines } from "./Answer";
import { api, type Citation, type RepositorySummary } from "./api";
import { Line } from "./Line";

interface Props {
  repository: RepositorySummary;
  citation: Citation;
  onClose: () => void;
}

/** Shows the whole cited file, scrolled to the cited lines. */
export function CodePanel({ repository, citation, onClose }: Props) {
  const { path, start_line: start, end_line: end } = citation;
  const [file, setFile] = useState<{ path: string; lines: string[] } | null>(null);
  const [error, setError] = useState("");
  const code = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api.file(repository.id, path, controller.signal).then(
      ({ content }) => setFile({ path, lines: content.split("\n") }),
      (problem) => controller.signal.aborted || setError(problem.message),
    );
    return () => controller.abort();
  }, [repository.id, path]);

  const shown = file?.path === path ? file.lines : null;
  useEffect(() => {
    code.current?.querySelector(`[data-line="${start}"]`)?.scrollIntoView?.({ block: "center" });
  }, [shown, start]);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    closeButton.current?.focus();
    return () => before?.focus();
  }, []);

  const address = path.split("/").map(encodeURIComponent).join("/");
  const { owner, name, commit_sha: commit } = repository;
  const github = `https://github.com/${owner}/${name}/blob/${commit}/${address}#L${start}-L${end}`;

  return (
    <aside
      className="code-panel"
      aria-label="Cited code"
      onKeyDown={(event) => event.key === "Escape" && onClose()}
    >
      <header>
        <div>
          <h2>{path}</h2>
          <p className="quiet">
            {citation.symbol && `${citation.symbol}, `}
            {lines(start, end)}
          </p>
        </div>
        <a href={github} target="_blank" rel="noreferrer">
          GitHub
        </a>
        <button ref={closeButton} onClick={onClose}>
          Close
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {!shown && !error && <p role="status">Loading…</p>}
      {shown && (
        <div className="code" ref={code} tabIndex={0} role="region" aria-label={path}>
          <pre>
            {shown.map((text, index) => {
              const number = index + 1;
              const cited = number >= start && number <= end;
              return <Line key={number} number={number} text={text} cited={cited} />;
            })}
          </pre>
        </div>
      )}
    </aside>
  );
}
