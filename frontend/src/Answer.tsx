import { memo } from "react";
import Markdown from "react-markdown";
import type { Citation } from "./api";
import { markCitations } from "./markCitations";

interface Props {
  content: string;
  citations: Citation[];
  complete: boolean;
  open: Citation | null;
  onOpen: (citation: Citation) => void;
}

/**
 * Shows an answer. Its text was written by a model that had read a stranger's code, so
 * it isn't trusted: HTML is dropped, images aren't loaded (that would tell their server
 * who is reading) and links can't be clicked. Only checked citations are buttons.
 */
export const Answer = memo(function Answer({ content, citations, complete, open, onOpen }: Props) {
  return (
    <article className="answer">
      <Markdown
        skipHtml
        disallowedElements={["img"]}
        rehypePlugins={[markCitations]}
        components={{
          a: ({ children, href }) => (
            <span>
              {children} ({href})
            </span>
          ),
          cite: ({ children }) => {
            const citation = citations.find(({ number }) => String(number) === children);
            if (!citation) return null;
            return (
              <button
                className="cite"
                aria-label={`Source ${citation.number}: ${place(citation)}`}
                aria-pressed={open === citation}
                title={place(citation)}
                onClick={() => onOpen(citation)}
              >
                {citation.number}
              </button>
            );
          },
        }}
      >
        {content}
      </Markdown>
      {citations.length > 0 && (
        <ol className="sources" aria-label="Sources">
          {citations.map((citation) => (
            <li key={citation.number}>
              <button aria-pressed={open === citation} onClick={() => onOpen(citation)}>
                <span className="cite">{citation.number}</span> {place(citation)}
              </button>
            </li>
          ))}
        </ol>
      )}
      {complete && citations.length === 0 && (
        <p className="notice">This answer cites no code, so nothing here backs it up.</p>
      )}
    </article>
  );
});

function place({ path, start_line, end_line }: Citation): string {
  return `${path}, ${lines(start_line, end_line)}`;
}

export function lines(start: number, end: number): string {
  return start === end ? `line ${start}` : `lines ${start} to ${end}`;
}
