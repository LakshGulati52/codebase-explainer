/** One numbered line of code. */
export function Line({ number, text, cited }: { number: number; text: string; cited?: boolean }) {
  return (
    <span className={cited ? "line cited" : "line"} data-line={number}>
      <span className="number" aria-hidden="true">
        {number}
      </span>
      {text}
      {"\n"}
    </span>
  );
}
