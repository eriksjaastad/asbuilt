// The page: show each message the server sends, newest only. ELK and rough are globals from index.html's scripts.
// A click on a box opens that box's code beside the chart. The chart stays; the panel is not part of the SVG.
import { boxAt, find, html } from "./code.js";
import { latest } from "./latest.js";
import { carries, hiddenBoxes, looked, markCounts, SAYS, showing, shown } from "./marks.js";
import { pipeline, resolveFocus } from "./pipeline.js";
import { prepare } from "./prepare.js";
import { keepLastGood, render } from "./render.js";
import { esc } from "./shapes.js";

const [elk, gen, keep] = [new ELK(), rough.generator(), keepLastGood()];
const chart = document.getElementById("chart");
const code = document.getElementById("code");
const source = document.getElementById("source");
const pipelineBtn = document.getElementById("pipeline");
const whole = document.getElementById("whole");
const markAll = document.getElementById("mark-all");
const markButtons = [...document.querySelectorAll("#toolbar [data-mark]")];
const marksNote = document.getElementById("marks-note");
const chosen = new Set();
let plan = null;
let open = null;
let focus = null;
let last = null;
let looks = null;
for (const button of markButtons) button.textContent = SAYS[button.dataset.mark];

const isBox = (box) => box !== null && typeof box === "object" && !Array.isArray(box);

// Collect all non-root box ids and arrow ids in `box`'s subtree.
const listed = (box) => {
  const [boxes, arrows] = [[], []];
  const walk = (node, top) => {
    if (!isBox(node)) return;
    if (!top && node.id !== undefined && node.id !== null) boxes.push(node.id);
    for (const edge of Array.isArray(node.edges) ? node.edges : []) {
      if (isBox(edge) && edge.id !== undefined && edge.id !== null) arrows.push(edge.id);
    }
    for (const child of Array.isArray(node.children) ? node.children : []) walk(child, false);
  };
  walk(box, true);
  return { boxes, arrows };
};

// The currently active pipeline focus box id if it still exists in `plan`, else null.
const focusId = () => (focus !== null && plan && find(plan, focus) ? focus : null);

// One reading of the current view: the pipeline when one is on, then the chosen marks.
// The empty line lives here so the chart and the toolbar cannot each decide it.
function picture() {
  const id = focusId();
  const base = id !== null ? pipeline(plan, id) : plan;
  const draw = shown(plan, id, [...chosen]);
  const empty = Boolean(chosen.size && draw && !draw.children?.length);
  const reached = id !== null ? (find(plan, id)?.labels?.[0]?.text ?? id) : null;
  return { base, draw, empty, line: empty ? carries([...chosen], reached, looks) : "" };
}

// Update the toolbar mark filter chip counts, disabled states, and hidden-boxes explanation note.
function sayHidden() {
  const view = picture();
  const tally = markCounts(view.base);
  for (const button of markButtons) {
    const count = tally[button.dataset.mark] ?? 0;
    button.textContent = `${SAYS[button.dataset.mark]} (${count})`;
    // A chosen mark stays clickable at 0, so it can still be turned off. aria-disabled, not
    // disabled, so a keyboard still reaches the chip and its reason.
    const off = count === 0 && !chosen.has(button.dataset.mark);
    button.setAttribute("aria-disabled", String(off));
    button.title = off ? `Meet Your Code found none in this view. ${looked([button.dataset.mark], looks)}` : "";
  }
  // The chart says the empty sentence. The toolbar line is only for a chart that still has boxes.
  if (!chosen.size || !plan || view.empty) {
    marksNote.textContent = "";
    return;
  }
  const [full, kept] = [listed(view.base), listed(view.draw)];
  const hidden = hiddenBoxes(view.base, kept.boxes);
  const arrows = full.arrows.filter((id) => !kept.arrows.includes(id)).length;
  marksNote.textContent = showing([...chosen], hidden, arrows, looks);
}

// Refresh the side code panel and pipeline/whole-chart buttons for the currently selected `open` box.
function showCode() {
  const box = plan && open !== null ? find(plan, open) : null;
  const body = html(box);
  source.innerHTML = body;
  // Whole chart sits in the toolbar, so the panel closes when it has no code to show.
  code.hidden = body === "";
  pipelineBtn.hidden = !box;
  whole.hidden = focus === null;
}

const show = latest(async (text) => {
  last = text;
  let ok = false;
  try {
    const state = JSON.parse(text);
    if (state?.ok === true) {
      prepare(state.plan);
      ok = true;
      [plan, looks] = [state.plan, state.looks];
    }
  } catch {
    // render turns a message it cannot read into the error panel
  }
  if (focus !== null) focus = resolveFocus(plan, focus);
  const view = picture();
  // An empty mark is a calm chart only for a plan the server accepted. An error, or a lost
  // connection, has to win, or the empty line hides it and becomes the last good chart.
  if (ok && view.empty) return `<p class="empty">${esc(view.line)}</p>`;
  return render(text, elk, gen, ok ? view.draw : null);
}, (svg) => {
  chart.innerHTML = keep(svg);
  showCode();
  sayHidden();
});

chart.addEventListener("click", (event) => {
  const id = boxAt(event);
  if (id === null) return;
  open = open === id ? null : id;
  showCode();
});

pipelineBtn.addEventListener("click", () => {
  if (open === null) return;
  focus = open;
  show(last);
});

whole.addEventListener("click", () => {
  focus = null;
  show(last);
});

document.getElementById("toolbar").addEventListener("click", (event) => {
  const button = event.target.closest("#mark-all, [data-mark]");
  if (!button || !last || button.getAttribute("aria-disabled") === "true") return;
  if (button === markAll) chosen.clear();
  else if (chosen.has(button.dataset.mark)) chosen.delete(button.dataset.mark);
  else chosen.add(button.dataset.mark);
  markAll.setAttribute("aria-pressed", String(chosen.size === 0));
  for (const mark of markButtons) mark.setAttribute("aria-pressed", String(chosen.has(mark.dataset.mark)));
  show(last);
});

const events = new EventSource("/events");
events.onmessage = (event) => show(event.data);
events.onerror = () => show(JSON.stringify({ ok: false, error: "Lost the connection to Meet Your Code. Trying again." }));
