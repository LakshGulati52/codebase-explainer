/** The parts of a Markdown syntax tree used here. */
interface Node {
  type: string;
  value?: string;
  tagName?: string;
  properties?: object;
  children?: Node[];
}

const MARKER = /\[\[cite:(\d+)\]\]/;

/**
 * Turns the server's [[cite:1]] markers into <cite> elements.
 *
 * It works on the parsed answer rather than the raw text, so a marker inside `code`
 * works too. The model can't make a <cite> itself, because HTML in answers is dropped.
 */
export function markCitations() {
  return (tree: Node) => visit(tree);
}

function visit(node: Node): void {
  node.children = node.children?.flatMap((child) => {
    if (child.type !== "text" || !child.value) {
      visit(child);
      return [child];
    }
    // Splitting on a pattern with one group gives: text, number, text, number, text.
    return child.value.split(MARKER).map((part, index): Node => {
      const text: Node = { type: "text", value: part };
      if (index % 2 === 0) return text;
      return { type: "element", tagName: "cite", properties: {}, children: [text] };
    });
  });
}
