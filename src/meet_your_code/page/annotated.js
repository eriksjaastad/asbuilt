// A function's real code with notes beside the lines they are about (#8806): "Tricky part" and
// "Common pattern" from annotate.py, and "Touches the outside" from the security facts' own lines.
// Every note was proven by the parser (D-002); this file only places and escapes them.
import { esc, titled } from "./overview.js";

export const NOTE_LABELS = { tricky: "Tricky part", outside: "Touches the outside", pattern: "Common pattern" };
const ORDER = Object.keys(NOTE_LABELS);

const isLine = (n) => Number.isInteger(n) && n > 0;

/** Every note on `box`, by line, tricky parts first on a line: its own notes and its security facts with a line. */
export function boxNotes(box, mode = "vibe") {
  const own = (Array.isArray(box?.notes) ? box.notes : []).filter(
    (n) => n && isLine(n.line) && n.kind in NOTE_LABELS && n.kind !== "outside" && typeof n.name === "string" && typeof n.text === "string"
  );
  const outside = (Array.isArray(box?.security) ? box.security : [])
    .filter((s) => s && isLine(s.fact?.line) && typeof s.plain === "string")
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

/** The box's source as numbered lines, cut into rows that start at each noted line, with that line's notes beside it. */
export function renderAnnotatedSource(box, mode = "vibe") {
  if (typeof box?.text !== "string" || !box.text) return "";
  const first = Array.isArray(box.lines) && isLine(box.lines[0]) ? box.lines[0] : null;
  const notes = first ? boxNotes(box, mode) : [];
  if (!notes.length) return `<pre>${esc(box.text)}</pre>`;
  const lines = box.text.split("\n");
  const last = first + lines.length - 1;
  const byLine = new Map();
  for (const note of notes.filter((n) => n.line >= first && n.line <= last)) {
    byLine.set(note.line, [...(byLine.get(note.line) || []), note]);
  }
  const rows = [];
  lines.forEach((text, i) => {
    const n = first + i;
    if (!rows.length || byLine.has(n)) rows.push({ notes: byLine.get(n) || [], code: [] });
    rows[rows.length - 1].code.push(`<span class="ov-ann-line"><span class="ov-ann-n" aria-hidden="true">${n}</span><span>${esc(text) || " "}</span></span>`);
  });
  const body = rows
    .map((row) => `<div class="ov-ann-row"><pre class="ov-ann-code">${row.code.join("")}</pre>` +
      `<div class="ov-ann-notes">${row.notes.map(noteHtml).join("")}</div></div>`)
    .join("");
  // The box keeps only its first lines (built.CAP): notes on the rest are listed, not placed.
  const later = notes.filter((n) => n.line > last);
  const laterHtml = later.length
    ? `<div class="ov-ann-later"><p>Further down, past the lines shown here:</p>${later.map(noteHtml).join("")}</div>`
    : "";
  return `<div class="ov-annotated">${body}</div>${laterHtml}`;
}
