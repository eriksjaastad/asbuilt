// A function's real code with notes beside the lines they are about (#8806): "Tricky part" and
// "Common pattern" from annotate.py, and "Touches the outside" from the security facts' own lines.
// Every note was proven by the parser (D-002); this file only places and escapes them. Both the
// overview's function cards and the chart's code panel (code.js) draw code through it.
import { titled } from "./code.js";
import { esc } from "./shapes.js";

export const NOTE_LABELS = { tricky: "Tricky part", outside: "Touches the outside", pattern: "Common pattern" };
const ORDER = Object.keys(NOTE_LABELS);

const isLine = (n) => Number.isInteger(n) && n > 0;

// The box's code as shown: its first line number, its lines, and how many of them are whole (a line
// cut at built.CHAR_CAP is not, and annotate.fit drops a note there for the same reason).
function shownOf(box) {
  if (typeof box?.text !== "string" || !box.text || !Array.isArray(box.lines) || !isLine(box.lines[0])) return null;
  const lines = box.text.split("\n");
  const cut = typeof box.rest === "string" && box.rest.startsWith("cut at");
  const end = isLine(box.lines[1]) ? box.lines[1] : box.lines[0] + lines.length - 1;
  return { first: box.lines[0], end, lines, whole: cut ? lines.length - 1 : lines.length };
}

/** Every note the box's code can show, by line, tricky parts first on a line: its own notes, and its
 * security facts on a whole shown line. A note past the shown lines carries `code` (that line's source). */
export function boxNotes(box, mode = "vibe") {
  const shown = shownOf(box);
  if (!shown) return [];
  const inBox = (n) => n >= shown.first && n <= shown.end;
  const own = (Array.isArray(box.notes) ? box.notes : []).filter(
    (n) => n && isLine(n.line) && inBox(n.line) && n.kind in NOTE_LABELS && n.kind !== "outside" &&
      typeof n.name === "string" && typeof n.text === "string" &&
      (n.line - shown.first < shown.whole || typeof n.code === "string")
  );
  const outside = (Array.isArray(box.security) ? box.security : [])
    .filter((s) => s && isLine(s.fact?.line) && typeof s.plain === "string" && s.fact.line - shown.first < shown.whole && s.fact.line >= shown.first)
    .map((s) => ({
      line: s.fact.line,
      kind: "outside",
      name: titled(s.fact),
      text: mode === "pro" && typeof s.expert === "string" && s.expert ? s.expert : s.plain,
    }));
  return [...own, ...outside].sort((a, b) => a.line - b.line || ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
}

/** The words on the source toggle: how many notes, and how many are tricky parts. */
export function sourceSummary(box, mode = "vibe") {
  const notes = boxNotes(box, mode);
  if (!notes.length) return "Source code";
  const tricky = notes.filter((n) => n.kind === "tricky").length;
  const count = `${notes.length} ${notes.length === 1 ? "note" : "notes"}`;
  return `Source code with ${count}${tricky ? `, ${tricky} tricky ${tricky === 1 ? "part" : "parts"}` : ""}`;
}

function noteHtml(note) {
  return `<p class="ov-ann-note ov-ann-${note.kind}"><strong>${esc(NOTE_LABELS[note.kind])}: ${esc(note.name)}</strong>` +
    ` <span class="ov-ann-at mono">line ${note.line}</span><br>${esc(note.text)}</p>`;
}

const lineHtml = (n, text) =>
  `<span class="ov-ann-line"><span class="ov-ann-n" aria-hidden="true">${n}</span><span>${esc(text) || " "}</span></span>`;

/** The box's source as numbered lines, cut into rows that start at each noted line, with that line's notes beside it. */
export function renderAnnotatedSource(box, mode = "vibe") {
  if (typeof box?.text !== "string" || !box.text) return "";
  const notes = boxNotes(box, mode);
  if (!notes.length) return `<pre>${esc(box.text)}</pre>`;
  const { first, lines } = shownOf(box);
  const last = first + lines.length - 1;
  const byLine = new Map();
  for (const note of notes.filter((n) => n.line <= last)) byLine.set(note.line, [...(byLine.get(note.line) || []), note]);
  const rows = [];
  lines.forEach((text, i) => {
    const n = first + i;
    if (!rows.length || byLine.has(n)) rows.push({ notes: byLine.get(n) || [], code: [] });
    rows[rows.length - 1].code.push(lineHtml(n, text));
  });
  // The box keeps only its first lines (built.CAP): a note further down comes with its own line of code.
  rows.push(...notes.filter((n) => n.line > last).map((n) => ({ notes: [n], code: [lineHtml(n.line, n.code)], later: true })));
  const body = rows
    .map((row, i) => (row.later && !rows[i - 1]?.later ? `<p class="ov-ann-gap">Further down (the lines between are not shown here):</p>` : "") +
      `<div class="ov-ann-row"><pre class="ov-ann-code">${row.code.join("")}</pre>` +
      `<div class="ov-ann-notes">${row.notes.map(noteHtml).join("")}</div></div>`)
    .join("");
  return `<div class="ov-annotated">${body}</div>`;
}
