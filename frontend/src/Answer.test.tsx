import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Answer } from "./Answer";
import { CITATION } from "./testing";

afterEach(cleanup);

function show(content: string, citations = [CITATION], complete = true) {
  const onOpen = vi.fn();
  const { container } = render(
    <Answer content={content} citations={citations} complete={complete} open={null} onOpen={onOpen} />,
  );
  return { container, onOpen };
}

test("a citation is a button that opens its source", () => {
  const { onOpen } = show("It logs in [[cite:1]].");
  fireEvent.click(screen.getByRole("button", { name: "Source 1: src/a b.py, lines 2 to 3" }));
  expect(onOpen).toHaveBeenCalledWith(CITATION);
});

test("citations work inside code, lists and bold text", () => {
  const { container } = show("- **a [[cite:1]]**\n- `b [[cite:1]]`");
  expect(container.querySelectorAll("li button.cite")).toHaveLength(2);
  expect(container.textContent).not.toContain("[[");
});

test("a citation the server never sent is not shown", () => {
  const { container } = show("x [[cite:9]]");
  expect(container.querySelectorAll("button.cite")).toHaveLength(0);
});

// What a hostile repository might talk the model into writing.
test.each([
  "<script>window.hacked = true</script>",
  '<img src=x onerror="window.hacked = true">',
  "![x](https://evil.example/track.png)",
  "[click](javascript:alert(1))",
  "[Log in again](https://evil.example)",
  "<https://evil.example>",
  "[x][y]\n\n[y]: https://evil.example",
  '<cite>1</cite><button class="cite">1</button>',
  "<iframe src=https://evil.example></iframe>",
])("hostile answer is harmless: %s", (content) => {
  const { container } = show(content, []);
  expect(container.querySelectorAll("a, img, script, iframe, button, [onerror]")).toHaveLength(0);
});

test("a link shows where it goes", () => {
  const { container } = show("[Log in again](https://evil.example)", []);
  expect(container.textContent).toContain("Log in again (https://evil.example)");
});

test("warns when nothing backs the answer up, but not while it is being written", () => {
  show("Trust me.", [], false);
  expect(screen.queryByText(/cites no code/)).toBeNull();
  cleanup();
  show("Trust me.", []);
  expect(screen.getByText(/cites no code/)).toBeTruthy();
});
