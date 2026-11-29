// One message from the server becomes what the page shows: the chart, or an error panel. It never throws, so a
// bad message can never leave the page blank. ELK and rough come in as arguments.
import { draw } from "./draw.js";
import { layout } from "./layout.js";
import { esc } from "./shapes.js";

const ERROR = '<pre class="error">';
/** Format an error message `text` inside an escaped `<pre class="error">` panel. */
export const panel = (text) => `${ERROR}${esc(text)}</pre>`;
const NOTE = "Out of date: this is the last good chart, from before the error above.";

// What render made becomes what the page shows. An error keeps the last good chart under its panel, dimmed and
// marked out of date, so a typo mid-edit does not blank the chart. With no good chart yet, only the panel.
export function keepLastGood() {
  let good = "";
  return (html) => {
    if (!html.startsWith(ERROR)) return (good = html);
    return good ? `${html}<div class="stale"><p>${NOTE}</p>${good}</div>` : html;
  };
}

/** Parse server state JSON `text` and return the drawn SVG string (for `picked` or `state.plan`), or an error panel. */
export async function render(text, elk, gen, picked = null) {
  try {
    const state = JSON.parse(text);
    if (state?.ok === true) return draw(await layout(picked ?? state.plan, elk), gen);
    return panel(state?.error ?? "The server sent a message the page cannot read.");
  } catch (error) {
    return panel(error?.message ?? error);
  }
}
