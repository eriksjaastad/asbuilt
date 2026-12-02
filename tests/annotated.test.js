import assert from "node:assert/strict";
import test from "node:test";
import { boxNotes, renderAnnotatedSource, sourceSummary } from "../src/meet_your_code/page/annotated.js";
import { html } from "../src/meet_your_code/page/code.js";
import { renderFunctionCard } from "../src/meet_your_code/page/overview.js";
import { esc } from "../src/meet_your_code/page/shapes.js";

const box = (extra = {}) => ({
  id: "t.py:f:10",
  name: "f()",
  file: "t.py",
  lines: [10, 14],
  text: "def f(x):\n    if not x:\n        return None\n    y = os.environ['K']\n    return y",
  notes: [{ line: 11, kind: "pattern", name: "guard clause", text: "If this condition holds, the function leaves." }],
  security: [{ fact: { kind: "env", how: "read", name: "K", line: 13 }, plain: "This reads K from the environment.", expert: "os.environ['K'] reads K." }],
  ...extra,
});

test("each note sits beside the line it is about, numbered with the file's own line numbers", () => {
  const out = renderAnnotatedSource(box());
  const rows = out.split('<div class="ov-ann-row">').slice(1);
  assert.equal(rows.length, 3); // line 10 alone, then a row from each noted line
  assert.match(rows[0], /<span class="ov-ann-n" aria-hidden="true">10<\/span>/);
  assert.doesNotMatch(rows[0], /class="ov-ann-note /);
  assert.match(rows[1], />11<\/span><span>    if not x:/);
  assert.match(rows[1], /Common pattern: guard clause/);
  assert.match(rows[2], />13<\/span>/);
  assert.match(rows[2], /Touches the outside: Reads an environment setting/);
  assert.match(rows[2], /This reads K from the environment\./);
});

test("Pro mode shows the code-level sentence for an outside note", () => {
  assert.equal(boxNotes(box(), "pro").find((n) => n.kind === "outside").text, "os.environ['K'] reads K.");
});

test("source text and note text are escaped", () => {
  const out = renderAnnotatedSource(box({
    text: "<script>alert(1)</script>\n<img src=x onerror=alert(1)>",
    lines: [1, 2],
    notes: [{ line: 2, kind: "tricky", name: "<b>x</b>", text: "<script>bad()</script>" }],
    security: [],
  }));
  assert.doesNotMatch(out, /<script>|<img|<b>x/);
  assert.match(out, /&#60;script&#62;alert\(1\)&#60;\/script&#62;/);
});

test("a note past the shown lines comes with its own line of code, and malformed notes are dropped", () => {
  const out = renderAnnotatedSource(box({
    lines: [10, 70],
    notes: [
      { line: 60, kind: "tricky", name: "error ignored", text: "This except does nothing.", code: "except OSError:" },
      { line: 61, kind: "pattern", name: "no code", text: "a later note without its line is not shown" },
      { line: 99, kind: "pattern", name: "outside the box", text: "past the box's own lines" },
      { line: "11", kind: "pattern", name: "x", text: "y" },
      { line: 11, kind: "made up", name: "x", text: "y" },
      { line: 11, kind: "outside", name: "x", text: "only security facts are outside notes" },
    ],
    security: [],
  }));
  const [shown, later] = out.split('<p class="ov-ann-gap">');
  assert.doesNotMatch(shown, /error ignored/);
  assert.match(later, /Further down/);
  assert.match(later, />60<\/span><span>except OSError:<\/span>/);
  assert.match(later, /Tricky part: error ignored/);
  assert.doesNotMatch(out, /only security facts|without its line|past the box/);
});

test("code with no notes is the plain source block, and the toggle counts notes and tricky parts", () => {
  assert.equal(renderAnnotatedSource(box({ notes: [], security: [] })), `<pre>${esc(box().text)}</pre>`);
  assert.equal(sourceSummary(box({ notes: [], security: [] })), "Source code");
  assert.equal(
    sourceSummary(box({ notes: [...box().notes, { line: 12, kind: "tricky", name: "a", text: "b" }] })),
    "Source code with 3 notes, 1 tricky part"
  );
});

test("the function card's source toggle opens the annotated code", () => {
  const card = renderFunctionCard(box(), {}, "", "vibe");
  assert.match(card, /<summary>Source code with 2 notes<\/summary>/);
  assert.match(card, /class="ov-annotated"/);
});

test("a line cut short at the character cap gets no note, since its construct may be in the part cut off", () => {
  const cut = box({
    text: "def f(x):\n    if not x:",
    lines: [10, 11],
    rest: "cut at 8,000 characters; the rest is in the file, lines 10-11.",
    notes: [{ line: 11, kind: "pattern", name: "guard clause", text: "t" }],
    security: [{ fact: { kind: "env", line: 11 }, plain: "p", expert: "e" }],
  });
  assert.deepEqual(boxNotes(cut), []);
});

test("the chart's code panel shows the same notes beside the code", () => {
  const { id, name, file, ...info } = box();
  const out = html({ id, labels: [{ text: name }], meet_your_code: info });
  assert.match(out, /class="ov-annotated"/);
  assert.match(out, /Common pattern: guard clause/);
});
