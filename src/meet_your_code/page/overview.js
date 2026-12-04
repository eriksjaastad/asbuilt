// Project overview and visual teaching page for Meet Your Code: draws each language's components,
// answers the five predictable technical questions on a chalkboard with dual-coded visual
// diagrams (D-002, D-028), and supports interactive explanations and Feynman teach-back.
import { renderAnnotatedSource, sourceSummary } from "./annotated.js";
import { titled } from "./code.js";

export const NO_PATH_LABEL = "No path from an entry point found by Meet Your Code";
export const NO_PATH_HINT = "Meet Your Code found nothing that runs this; worth asking your agent";
export const PACKAGES_TITLE = "Packages this project declares";

// [state key, payload field, label]: the component sets a project can have, in this order.
const SECTIONS = [
  ["py", "components", "Python"],
  ["js", "js_components", "JavaScript / TypeScript"],
];

const KIND_LABELS = {
  commands: "Commands",
  "web pages": "Web pages",
  scripts: "Scripts",
  other: "Other",
};

const BADGE_CLASS = {
  env: "ov-badge-env",
  input: "ov-badge-input",
  writes: "ov-badge-writes",
  "calls out": "ov-badge-calls-out",
  model: "ov-badge-model",
};

const BADGE_DESCRIPTIONS = {
  env: "uses environment settings",
  input: "reads user input",
  writes: "writes files",
  "calls out": "network or external program",
  model: "calls LLM SDK",
};

// Hand-drawn inline SVGs matching the Meet Your Code landing page stroke/fill language.
const QUESTION_SVGS = {
  secrets: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><circle cx="16" cy="20" r="9" fill="#f3df86"/><circle cx="15" cy="20" r="2.5" fill="#fbf8f2"/><path d="M25 20h17M36 20v6M41 20v5"/></svg>`,
  network_failures: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><circle cx="24" cy="21" r="12" fill="#f1a9a0"/><path d="M20 6h8M24 6v3M24 21l6-4"/><path d="M9 34c9-3 21-3 30 0"/></svg>`,
  data_and_writes: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="7" width="18" height="26" rx="2" fill="#a9cff2"/><circle cx="21" cy="20" r="1.4" fill="#2b2925"/><path d="M29 20h12M36 15l5 5-5 5"/></svg>`,
  libraries: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="21" width="15" height="12" rx="2" fill="#bfe3d0"/><rect x="26" y="21" width="15" height="12" rx="2" fill="#f3df86"/><rect x="16" y="7" width="16" height="12" rx="2" fill="#a9cff2"/></svg>`,
  architecture: `<svg class="ov-q-icon" viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="7" width="14" height="11" rx="2" fill="#dcd0ee"/><rect x="29" y="7" width="14" height="11" rx="2" fill="#a9cff2"/><rect x="17" y="24" width="14" height="11" rx="2" fill="#f3df86"/><path d="M12 18v8h5M36 18v8h-5"/></svg>`,
};

const BUBBLE_SVG = `<svg viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M7 9c13-1 25-1 34 1 2 0 3 2 3 4l-1 14c0 2-1 4-4 4H23l-8 6 1-6H9c-2 0-3-2-3-4l1-15c0-2 0-4 0-4z" fill="#a9cff2"/><path d="M21 15c1-4 7-4 7 1 0 3-4 3-4 6"/><path d="M24 25v1"/></svg>`;
const PENCIL_SVG = `<svg viewBox="0 0 48 40" aria-hidden="true" fill="none" stroke="#2b2925" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="M9 32l5-1 23-23-4-4-23 23z" fill="#f1a9a0"/><path d="M30 7l4 4"/><path d="M8 36c9-2 19 1 31-1"/></svg>`;

const HTML_ENTITIES = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

/** Escape arbitrary text for safe interpolation into HTML text and attribute values. */
export function esc(value) {
  return String(value ?? "")
    .replace(/[\0-\b\v\f\x0E-\x1F\p{Cs}\uFFFE\uFFFF]/gu, "\uFFFD")
    .replace(/[&<>"']/g, (ch) => HTML_ENTITIES[ch]);
}

/** Return trimmed `url` if it begins with `http://` or `https://`, else `""`. */
export function safeUrl(url) {
  if (typeof url !== "string") return "";
  const trimmed = url.trim();
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  return "";
}

export { titled };

const list = (value) => (Array.isArray(value) ? value : []);

// Map a component group kind to its CSS badge class name.
function kindClass(kind) {
  if (kind === "commands") return "ov-kind-commands";
  if (kind === "web pages") return "ov-kind-web-pages";
  if (kind === "scripts") return "ov-kind-scripts";
  return "ov-kind-other";
}

// Format count `n` with singular `one` or plural `many`.
function plural(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

/** The component sets present in the payload, as {key, label, info}. */
export function sections(data) {
  return SECTIONS.filter(([, field]) => data?.[field] && typeof data[field] === "object").map(
    ([key, field, label]) => ({ key, label, info: data[field] })
  );
}

// Resolve the relative source file path that owns `member`.
function fileOf(member, boxes) {
  return boxes[member.id]?.file || member.file || String(member.id).split(":")[0];
}

// Group a list of component or no-path `members` by their owning source file in insertion order.
function byFile(members, boxes) {
  const grouped = new Map();
  for (const member of members) {
    const file = fileOf(member, boxes);
    if (!grouped.has(file)) grouped.set(file, []);
    grouped.get(file).push(member);
  }
  return [...grouped.entries()];
}

// Render an `.ov-notice` banner listing `items` under `title`, or `""` when `items` is empty.
function notice(title, items, role = "status") {
  return items.length
    ? `<div class="ov-notice" role="${role}"><strong>${esc(title)} (${items.length}):</strong><ul class="ov-detail-list">${items
        .map((item) => `<li class="mono">${esc(item)}</li>`)
        .join("")}</ul></div>`
    : "";
}

/** Render the project overview header with counts and compact notices for any unread, skipped, or unproven items. */
export function renderHeader(data) {
  const found = sections(data);
  const boxes = data?.boxes && typeof data.boxes === "object" ? data.boxes : {};
  const comps = found.reduce((n, s) => n + list(s.info.components).length, 0);
  const summary = [
    plural(comps, "component", "components"),
    plural(list(data?.files).length, "file", "files"),
    plural(Object.keys(boxes).length, "function / class", "functions / classes"),
    plural(list(data?.packages).length, "package", "packages"),
  ];
  const jsError = data?.js_error
    ? `<div class="ov-notice ov-error" role="alert"><strong>JavaScript / TypeScript was not charted:</strong> ${esc(
        data.js_error
      )}</div>`
    : "";
  const notices = [
    jsError,
    notice("Files Meet Your Code could not read", list(data?.not_read), "alert"),
    ...found.flatMap((s) => [
      notice(`${s.label}: entry points that reach no charted function`, list(s.info.entries_reaching_nothing)),
      notice(`${s.label}: entry points Meet Your Code could not prove`, list(s.info.not_proven)),
    ]),
    notice("Skipped", list(data?.skipped)),
  ]
    .filter(Boolean)
    .join("");
  return `
    <header class="ov-header">
      <div class="ov-title-row">
        <h1 class="ov-title">${esc(data?.project || "Project")}</h1>
        <span class="ov-lang-tag">${esc(found.map((s) => s.label).join(" + ") || "No components")}</span>
      </div>
      <p class="ov-summary">${esc(summary.join(" · "))}</p>
      ${notices ? `<div class="ov-notices-row">${notices}</div>` : ""}
    </header>
  `;
}

/** Render the sidebar listing declared project packages, their registry links, and any unreadable manifests. */
export function renderPackages(packages, unreadable = [], read = [], notRead = []) {
  const items = list(packages);
  const missed = list(unreadable);
  const from = list(read).length
    ? `<p class="ov-card-meta">From ${esc(list(read).join(", "))} in the project folder only.</p>`
    : `<p class="ov-card-meta">No pyproject.toml, requirements.txt or package.json found.</p>`;
  const body = items.length
    ? `<ul class="ov-pkg-list">${items
        .map((pkg) => {
          const href = safeUrl(pkg?.url);
          const nameHtml = href
            ? `<a class="ov-pkg-link mono" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(pkg.name)}</a>`
            : `<span class="ov-pkg-link mono">${esc(pkg?.name ?? "")}</span>`;
          const specHtml = pkg?.spec ? `<span class="ov-pkg-spec mono">${esc(pkg.spec)}</span>` : "";
          const scopeTag = pkg?.dev
            ? `<span class="ov-tag-dev">dev</span>`
            : `<span class="ov-tag-runtime">runtime</span>`;
          const extraTags = list(pkg?.tags)
            .map((tag) => `<span class="ov-tag-reg">${esc(tag)}</span>`)
            .join("");
          const regTag = pkg?.registry ? `<span class="ov-tag-reg">${esc(pkg.registry)}</span>` : "";
          const summaryText = typeof pkg?.summary === "string" ? pkg.summary.trim() : "";
          const summaryHtml = summaryText ? `<p class="pkg-summary">${esc(summaryText)}</p>` : "";
          return `
            <li class="ov-pkg-item">
              <div class="ov-pkg-top">${nameHtml}${specHtml}</div>
              ${summaryHtml}
              <div class="ov-pkg-tags">${scopeTag}${extraTags}${regTag}</div>
            </li>
          `;
        })
        .join("")}</ul>`
    : missed.length
      ? ""
      : list(read).length
        ? `<p class="ov-card-meta">No packages declared there.</p>`
        : "";
  const missedHtml = missed.length
    ? `<div class="ov-notice" role="alert"><strong>Could not read:</strong> ${esc(
        missed.join(", ")
      )}. The packages it declares are not listed.</div>`
    : "";
  return `
    <aside class="ov-sidebar ov-packages" aria-label="${esc(PACKAGES_TITLE)}">
      <h2>${esc(PACKAGES_TITLE)} <span class="ov-count">${items.length}</span></h2>
      ${from}
      ${missedHtml}
      ${notice("Declared there but not read", list(notRead))}
      ${body}
    </aside>
  `;
}

/** Render one function or class detail card (`box`). In `vibe` mode, hides raw `Expert:` code syntax to keep reading light. */
export function renderFunctionCard(box, allBoxes = {}, extraMeta = "", mode = "pro") {
  if (!box || typeof box !== "object") return "";
  const lines =
    Array.isArray(box.lines) && box.lines.length === 2 ? `lines ${box.lines[0]}–${box.lines[1]}` : "";
  const whyHtml = extraMeta ? `<p class="ov-fn-why">${esc(extraMeta)}</p>` : "";

  const badges = list(box.badges);
  const badgesHtml = badges.length
    ? `<div class="ov-badges">${badges
        .map((badge) => {
          const cls = BADGE_CLASS[badge] || "";
          const desc = BADGE_DESCRIPTIONS[badge] ? ` title="${esc(BADGE_DESCRIPTIONS[badge])}"` : "";
          return `<span class="ov-badge ${cls}"${desc}>${esc(badge)}</span>`;
        })
        .join("")}</div>`
    : "";

  const plainHtml = list(box.plain)
    .filter((line) => typeof line === "string")
    .map((line) => `<p class="ov-plain">${esc(line)}</p>`)
    .join("");

  const provenHtml =
    typeof box.proven === "string" && box.proven ? `<p class="ov-proven">${esc(box.proven)}</p>` : "";

  const secNotes = list(box.security).filter((note) => note && typeof note.plain === "string");
  const securityHtml = secNotes.length
    ? `<div class="ov-security">
        <p class="ov-security-head">Security: ${plural(secNotes.length, "thing", "things")} to know</p>
        ${secNotes
          .map((note, idx) => {
            if (mode === "vibe") {
              return `<div class="ov-security-item">
                <p><strong>${idx + 1}. ${esc(titled(note.fact))}</strong></p>
                <p>${esc(note.plain)}</p>
              </div>`;
            }
            const expertHtml =
              typeof note.expert === "string" && note.expert
                ? `<p><strong>Expert:</strong> ${esc(note.expert)}</p>`
                : "";
            return `<div class="ov-security-item">
              <p><strong>${idx + 1}. ${esc(titled(note.fact))}</strong></p>
              <p><strong>Plain:</strong> ${esc(note.plain)}</p>
              ${expertHtml}
            </div>`;
          })
          .join("")}
      </div>`
    : "";

  const calls = list(box.calls);
  const shownCalls = mode === "vibe" ? calls.slice(0, 4) : calls;
  const hiddenCalls = calls.length - shownCalls.length;
  const callsHtml = calls.length
    ? `<div class="ov-calls"><strong>Calls:</strong> ${shownCalls
        .map((calleeId) => {
          const target = allBoxes[calleeId];
          const label = target
            ? target.file && target.file !== box.file
              ? `${target.name} (${target.file})`
              : target.name
            : calleeId;
          return `<span class="ov-call-chip mono">${esc(label)}</span>`;
        })
        .join("")}${hiddenCalls > 0 ? `<span class="ov-call-chip">+${hiddenCalls} more</span>` : ""}</div>`
    : "";

  const restHtml = typeof box.rest === "string" && box.rest ? `<p class="ov-rest">${esc(box.rest)}</p>` : "";
  const sourceHtml =
    typeof box.text === "string" && box.text.length > 0
      ? `<details class="ov-source">
        <summary>${esc(sourceSummary(box, mode))}</summary>
        ${renderAnnotatedSource(box, mode)}
        ${restHtml}
      </details>`
      : "";

  return `
    <article class="ov-fn-card" data-box-id="${esc(box.id)}">
      <div class="ov-fn-head">
        <span class="ov-fn-name mono">${esc(box.name)}</span>
        ${lines ? `<span class="ov-fn-lines mono">${esc(lines)}</span>` : ""}
      </div>
      ${whyHtml}
      ${badgesHtml}
      ${plainHtml}
      ${provenHtml}
      ${securityHtml}
      ${callsHtml}
      ${sourceHtml}
    </article>
  `;
}

// Render the breadcrumb bar with a Back button and `trail` HTML.
function back(trail) {
  return `
    <div class="ov-breadcrumb">
      <button type="button" class="ov-back-btn" data-action="back">&larr; Back</button>
      <span>${trail}</span>
    </div>
  `;
}

// Build the tab descriptors (component groups, shared helpers, and no-path definitions) for a language `info`.
function tabsOf(info) {
  return [
    ...list(info.groups).map((g) => ({
      id: `group:${g.kind}`,
      label: KIND_LABELS[g.kind] || g.kind,
      count: list(g.components).length,
      unit: ["component", "components"],
    })),
    { id: "shared", label: "Shared helpers", count: list(info.shared).length, unit: ["file", "files"] },
    {
      id: "no_path_found",
      label: NO_PATH_LABEL,
      count: list(info.no_path_found).length,
      unit: ["function / class", "functions / classes"],
    },
  ];
}

// Human-readable label for a tab identifier (`shared`, `no_path_found`, or `group:<kind>`).
function tabLabel(tab) {
  if (tab === "shared") return "Shared helpers";
  if (tab === "no_path_found") return NO_PATH_LABEL;
  const kind = String(tab).replace(/^group:/, "");
  return KIND_LABELS[kind] || kind;
}

// Render the Python / JavaScript language switcher when a project has components in both languages.
function renderSwitcher(found, section) {
  return found.length > 1
    ? `<nav class="ov-tabs" aria-label="Languages">${found
        .map(
          (s) =>
            `<button type="button" class="ov-tab" data-action="select-section" data-section="${esc(s.key)}" aria-pressed="${
              s.key === section.key ? "true" : "false"
            }">${esc(s.label)} <span class="ov-count">${list(s.info.components).length}</span></button>`
        )
        .join("")}</nav>`
    : "";
}

// The first screen: one card per group, so a big project opens as a handful of groups;
// a group holding parts the merge changed says how many (#9326).
function renderGroups(found, section, changed = new Set()) {
  const language = LANGUAGES[section.key];
  const counts = {};
  for (const comp of list(section.info.components)) {
    const tab = `group:${comp.kind}`;
    if (changed.has(`component:${language}:${comp.name}`)) counts[tab] = (counts[tab] || 0) + 1;
  }
  counts.shared = list(section.info.shared).filter((s) => changed.has(`shared:${language}:${s.file || s.name}`)).length;
  const cards = tabsOf(section.info)
    .map(
      (tab) => `
        <button type="button" class="${counts[tab.id] ? "ov-card ov-changed" : "ov-card"}" data-action="select-tab" data-tab="${esc(tab.id)}">
          <div class="ov-card-head"><span class="ov-card-title">${esc(tab.label)}</span>${
            counts[tab.id] ? `<span class="ov-changed-badge">${esc(`${counts[tab.id]} changed`)}</span>` : ""
          }</div>
          <div class="ov-card-meta">${esc(plural(tab.count, ...tab.unit))}</div>
        </button>
      `
    )
    .join("");
  return `<h2 class="ov-section-head">Explore the parts of your app</h2>${renderSwitcher(found, section)}<div class="ov-grid">${cards}</div>`;
}

// Render the horizontal group navigation tabs above an opened group view.
function renderTabs(found, section, state) {
  return `${renderSwitcher(found, section)}
    <nav class="ov-tabs" aria-label="Component groups">
      ${tabsOf(section.info)
        .map(
          (tab) =>
            `<button type="button" class="ov-tab" data-action="select-tab" data-tab="${esc(tab.id)}" aria-pressed="${
              state.tab === tab.id ? "true" : "false"
            }">${esc(tab.label)} <span class="ov-count">${tab.count}</span></button>`
        )
        .join("")}
    </nav>
  `;
}

// Render a single component's lesson and file grid, or the function cards inside one opened `state.file`.
function renderComponent(comp, boxes, state, lessonHtml = "") {
  const members = list(comp.members);
  const files = byFile(members, boxes);
  const kind = KIND_LABELS[comp.kind] || comp.kind;
  const opened = state.file && files.find(([file]) => file === state.file);
  if (opened) {
    const [file, inFile] = opened;
    return `
      ${back(`${esc(kind)} / ${esc(comp.name)} / <strong class="mono">${esc(file)}</strong>`)}
      <div class="ov-detail-header">
        <h2 class="mono">${esc(file)}</h2>
        <div class="ov-card-meta">${esc(plural(inFile.length, "function / class", "functions / classes"))} in ${esc(comp.name)}</div>
      </div>
      <div class="ov-fn-list">${inFile.map((m) => renderFunctionCard(boxes[m.id], boxes, m.why || "", state.mode)).join("")}</div>
    `;
  }
  const ways = list(comp.ways_in);
  const cards = files.length
    ? `<div class="ov-grid">${files
        .map(
          ([file, inFile]) => `
            <button type="button" class="ov-card" data-action="open-file" data-file="${esc(file)}">
              <div class="ov-card-head"><span class="ov-card-title mono">${esc(file)}</span></div>
              <div class="ov-card-meta">${esc(plural(inFile.length, "function / class", "functions / classes"))}</div>
            </button>
          `
        )
        .join("")}</div>`
    : `<p class="ov-empty">This component has no charted functions or classes.</p>`;
  return `
    ${back(`${esc(kind)} / <strong>${esc(comp.name)}</strong>`)}
    <div class="ov-detail-header">
      <h2>
        <span>${esc(comp.name)}</span>
        <span class="ov-kind-badge ${kindClass(comp.kind)}">${esc(comp.kind)}</span>
      </h2>
      <div class="ov-card-meta">${esc(plural(files.length, "file", "files"))} · ${esc(
    plural(members.length, "function / class", "functions / classes")
  )}</div>
      ${ways.length ? `<ul class="ov-detail-list">${ways.map((w) => `<li class="mono">${esc(w)}</li>`).join("")}</ul>` : ""}
    </div>
    ${lessonHtml}
    ${cards}
  `;
}

// Render one shared-helper file `item`: its lesson, then its function cards with the components that reach each.
function renderShared(item, boxes, mode = "vibe", lessonHtml = "") {
  const cards = list(item.members)
    .map((member) => {
      const reasons = Array.isArray(member.used_by)
        ? `used by ${member.used_by.join(", ")}`
        : member.used_by && typeof member.used_by === "object"
          ? Object.entries(member.used_by)
              .map(([c, why]) => `${c}: ${why}`)
              .join("; ")
          : "";
      return renderFunctionCard(boxes[member.id], boxes, reasons, mode);
    })
    .join("");
  return `
    ${back(`Shared helpers / <strong>${esc(item.name)}</strong>`)}
    <div class="ov-detail-header">
      <h2>
        <span class="mono">${esc(item.file || item.name)}</span>
        <span class="ov-kind-badge ov-kind-shared">shared</span>
      </h2>
      <div class="ov-card-meta">Used by: ${esc(list(item.used_by).join(", "))}</div>
    </div>
    ${lessonHtml}
    <div class="ov-fn-list">${cards}</div>
  `;
}

// Render the definitions with no static call path from a detected entry point, grouped by file.
function renderNoPath(info, boxes, mode = "vibe") {
  const files = byFile(list(info.no_path_found), boxes);
  const intro = `
    <div class="ov-detail-header">
      <h2>${esc(NO_PATH_LABEL)}</h2>
      <p class="ov-soft-hint">${esc(NO_PATH_HINT)}</p>
      <div class="ov-card-meta">
        Meet Your Code did not find a static call path from a detected entry point to these definitions.
        This does not mean they are unused — dynamic calls, callbacks, plugins, or external callers are not followed.
      </div>
    </div>
  `;
  const body = files.length
    ? files
        .map(
          ([file, members]) => `
            <section class="ov-file-section">
              <h3 class="ov-file-heading mono">
                <span>${esc(file)}</span>
                <span class="ov-count">${plural(members.length, "item", "items")}</span>
              </h3>
              <div class="ov-fn-list">${members.map((m) => renderFunctionCard(boxes[m.id], boxes, "", mode)).join("")}</div>
            </section>
          `
        )
        .join("")
    : `<p class="ov-empty">Every charted definition was reached from at least one detected entry point.</p>`;
  return `${intro}${body}`;
}

// Render the component cards belonging to one group `kind` (`commands`, `web pages`, `scripts`, or `other`);
// the ones the merge changed (#9326) come first and are marked.
function renderGroup(info, boxes, kind, isChanged = () => false) {
  const comps = new Map(list(info.components).map((c) => [c.name, c]));
  const group = list(info.groups).find((g) => g.kind === kind);
  const cards = list(group?.components)
    .map((name) => comps.get(name))
    .filter(Boolean)
    .sort((a, b) => isChanged(b.name) - isChanged(a.name))
    .map((comp) => {
      const members = list(comp.members);
      const files = new Set(members.map((m) => fileOf(m, boxes))).size;
      const ways = list(comp.ways_in);
      const preview = ways.slice(0, 2);
      const waysHtml = preview.length
        ? `<ul class="ov-card-ways">${preview.map((w) => `<li class="mono">${esc(w)}</li>`).join("")}${
            ways.length > preview.length ? `<li>+${ways.length - preview.length} more</li>` : ""
          }</ul>`
        : "";
      return `
        <button type="button" class="${isChanged(comp.name) ? "ov-card ov-changed" : "ov-card"}" data-action="open-component" data-component="${esc(comp.name)}">
          <div class="ov-card-head">
            <span class="ov-card-title">${esc(comp.name)}</span>
            ${isChanged(comp.name) ? `<span class="ov-changed-badge">changed</span>` : ""}
            <span class="ov-kind-badge ${kindClass(comp.kind)}">${esc(comp.kind)}</span>
          </div>
          <div class="ov-card-meta">${esc(plural(files, "file", "files"))} · ${esc(
        plural(members.length, "function / class", "functions / classes")
      )}</div>
          ${waysHtml}
        </button>
      `;
    })
    .join("");
  return cards ? `<div class="ov-grid">${cards}</div>` : `<p class="ov-empty">No components in this group.</p>`;
}

export const QUESTIONS_TITLE = "Questions you'll be asked";
export const CARDS_SHOWN = 12; // a question can point at dozens of functions; more than this buries the answer
export const MODES = [
  ["vibe", "Vibe coder"],
  ["pro", "Pro"],
];

// The saved Vibe/Pro choice.
const MODE_KEY = "meet-your-code-mode";

// The remembered mode: a per-viewer convenience, so a blocked or empty storage just means "vibe".
export const modeStore = {
  get() {
    try {
      return globalThis.localStorage?.getItem(MODE_KEY) === "pro" ? "pro" : "vibe";
    } catch {
      return "vibe";
    }
  },
  set(mode) {
    try {
      globalThis.localStorage?.setItem(MODE_KEY, mode);
    } catch {
      // A private window or blocked storage: the switch still works for this visit.
    }
  },
};

function renderModes(mode) {
  return `<div class="ov-modes" role="group" aria-label="How to explain">${MODES.map(
    ([value, label]) =>
      `<button type="button" class="ov-tab" data-action="set-mode" data-mode="${value}" aria-pressed="${
        mode === value ? "true" : "false"
      }">${esc(label)}</button>`
  ).join("")}</div>`;
}

// Short parser-proven count badge for a question card in the Questions rail, or `""` when counts are absent.
function questionPill(q) {
  const c = q?.counts;
  if (!c || typeof c !== "object") {
    const keys = list(q?.named_keys);
    return keys.length ? plural(keys.length, "named key", "named keys") : "";
  }
  if (q.id === "secrets") {
    if (c.named_keys) return plural(c.named_keys, "named key", "named keys");
    return plural(c.total ?? 0, "env read", "env reads");
  }
  if (q.id === "network_failures") {
    if (!c.total) return "0 outbound calls";
    const unknown = c.unknown_catch ? ` · ${c.unknown_catch} unproven` : "";
    return `${c.caught ?? 0} in try · ${c.uncaught ?? 0} open${unknown}`;
  }
  if (q.id === "data_and_writes") {
    return `${plural(c.entry_components ?? 0, "entry", "entries")} · ${plural(c.write_boxes ?? 0, "write", "writes")}`;
  }
  if (q.id === "libraries") {
    return `${c.runtime ?? 0} runtime · ${c.dev ?? 0} dev`;
  }
  if (q.id === "architecture") {
    return `${plural(c.components ?? 0, "part", "parts")} · ${c.shared_files ?? 0} shared`;
  }
  return "";
}

function questionIcon(id) {
  return QUESTION_SVGS[id] || QUESTION_SVGS.architecture;
}

/** The panel of questions a technical person may ask, from `/teach.json` (`teach`), or a notice when it failed. */
export function renderQuestions(teach, state = {}) {
  if (teach === undefined || teach === null) return "";
  if (teach.error) {
    return `<aside class="ov-sidebar ov-questions" aria-label="${esc(QUESTIONS_TITLE)}">
      <h2>${esc(QUESTIONS_TITLE)}</h2>
      <p class="ov-error" role="alert">Could not load the questions: ${esc(teach.error)}</p>
    </aside>`;
  }
  const items = list(teach.questions).filter((q) => q && typeof q.id === "string");
  return `<aside class="ov-sidebar ov-questions" aria-label="${esc(QUESTIONS_TITLE)}">
    <h2>${esc(QUESTIONS_TITLE)}</h2>
    ${renderModes(state.mode)}
    <p class="ov-card-meta">Pick a question to see your plain-English answer, visual map, and practice box.</p>
    <ol class="ov-question-list">${items
      .map((q) => {
        const pill = questionPill(q);
        return `<li><button type="button" class="ov-question" data-action="select-question" data-question="${esc(
          q.id
        )}" aria-pressed="${state.question === q.id ? "true" : "false"}">${questionIcon(q.id)}<span class="ov-q-body"><span class="ov-q-text">${esc(
          q.question
        )}</span>${pill ? `<span class="ov-q-pill">${esc(pill)}</span>` : ""}</span></button></li>`;
      })
      .join("")}</ol>
  </aside>`;
}

// Five angles cycled by the "Explain it a different way" button (#9293); Pro view stays on the mode switch.
export const ANGLES = ["analogy", "visual", "pseudocode", "story", "example"];

const strings = (items) => list(items).filter((x) => typeof x === "string");


// Who wrote these words: Meet Your Code from the parsed code, or the user's AI model (which Meet Your Code did not check).
function sourceLine(result) {
  return result?.source === "model"
    ? `<p class="ov-card-meta">Written by your AI model from the facts Meet Your Code found; its wording was not checked.</p>`
    : `<p class="ov-card-meta">Written by Meet Your Code from what it read in your code.</p>`;
}

/** The lesson `explain` returned, or the error that stopped it. */
export function renderLesson(result) {
  if (!result) return "";
  if (result.error) return `<p class="ov-error" role="alert">Could not explain this: ${esc(result.error)}</p>`;
  if (result.pending) return `<p class="ov-card-meta" role="status">Working on it…</p>`;
  const angle = typeof result.angle === "string" && result.angle ? `<p class="ov-lesson-angle"><strong>${esc(result.angle)}</strong></p>` : "";
  const showAnalogy =
    result.analogy &&
    (result.source === "model" || !result.style || result.style === "analogy") &&
    !String(result.lesson).includes(result.analogy);
  return `<div class="ov-lesson">
    ${angle}
    ${sourceLine(result)}
    <p>${esc(result.lesson)}</p>
    ${showAnalogy ? `<p class="ov-lesson-analogy"><em>${esc(result.analogy)}</em></p>` : ""}
    ${result.check_question ? `<p class="ov-lesson-prompt"><strong>Try explaining it back:</strong> ${esc(result.check_question)}</p>` : ""}
  </div>`;
}

const VERDICT_TEXT = {
  solid: "Your AI model judged every fact you gave as right.",
  partial: "Your AI model judged what you said as right, with some facts left out.",
  needs_review: "Your AI model judged something wrong or missing. Look again at the facts below.",
};

// Teach-back items (#9297): what the code does, and the lines it was parsed from. Every fact is
// checked; a long list shows its first few and says how many more there are.
const SHOWN_FACTS = 8;
function facts(title, items) {
  const rows = list(items).filter((x) => x && typeof x.text === "string");
  if (!rows.length) return "";
  const where = (x) => (typeof x.where === "string" && x.where ? ` <span class="ov-where">${esc(x.where)}</span>` : "");
  const more = rows.length > SHOWN_FACTS ? `<li>…and ${rows.length - SHOWN_FACTS} more</li>` : "";
  return `<p><strong>${esc(title)}</strong></p><ul>${rows.slice(0, SHOWN_FACTS).map((x) => `<li>${esc(x.text)}${where(x)}</li>`).join("")}${more}</ul>`;
}

/** A teach-back result. Offline (`not_checked`) it never says right or wrong: it shows what the code does. */
export function renderCheck(result, answer = "") {
  // The question's answer is often already on the page: point at it rather than print it twice.
  const codeDoes = (text) =>
    text && text === answer
      ? `<p>Compare your words with the answer above.</p>`
      : `<p class="ov-answer">${esc(text)}</p>`;
  if (!result) return "";
  if (result.error) return `<p class="ov-error" role="alert">Could not check this: ${esc(result.error)}</p>`;
  if (result.pending) return `<p class="ov-card-meta" role="status">Checking…</p>`;
  // Only a model's judgement is ever shown as a verdict; anything else reads as unchecked, never as a pass.
  if (result.source !== "model" || !Object.hasOwn(VERDICT_TEXT, result.verdict)) {
    return `<div class="ov-check" data-verdict="not_checked">
      <p><strong>Meet Your Code can't tell whether your explanation is right.</strong> It can show you what your code does.</p>
      ${codeDoes(result.what_the_code_does)}
      ${facts("You named these. Check you said what the code does:", result.named)}
      ${facts("You missed these:", result.missed)}
      ${facts("Not found in your code:", result.not_found)}
    </div>`;
  }
  return `<div class="ov-check" data-verdict="${esc(result.verdict)}">
    ${sourceLine(result)}
    <p><strong>${esc(VERDICT_TEXT[result.verdict])}</strong></p>
    ${facts("You got these right:", result.right)}
    ${facts("You got these wrong:", result.wrong)}
    ${facts("You missed these:", result.missed)}
    ${facts("Not found in your code:", result.not_found)}
    ${result.coach_reply ? `<p>${esc(result.coach_reply)}</p>` : ""}
    <p class="ov-card-meta">What the code does: ${esc(result.what_the_code_does)}</p>
  </div>`;
}

// Break a multi-sentence Vibe answer into a bold chalkboard lead + short scannable bullets.
function renderChalkAnswer(text, mode) {
  const raw = String(text ?? "");
  if (mode === "pro") {
    return `<p class="ov-answer mono" data-mode="pro">${esc(raw)}</p>`;
  }
  const sentences = raw
    .trim()
    .split(/(?<=[.!?])\s+(?=[A-Z0-9"'])/)
    .filter(Boolean);
  if (sentences.length <= 1) {
    return `<p class="ov-answer" data-mode="vibe">${esc(raw)}</p>`;
  }
  const [lead, ...rest] = sentences;
  return `<div class="ov-answer" data-mode="vibe">
    <p class="ov-ans-lead">${esc(lead)}</p>
    <ul class="ov-ans-points">${rest.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
  </div>`;
}

const CHALK_STROKE = { chalk: "#f1ede3", yellow: "#f3df86", blue: "#a9cff2", muted: "#b9c4be" };

function clipText(raw, max) {
  const chars = [...String(raw ?? "")];
  return esc(chars.length > max ? `${chars.slice(0, max - 1).join("")}…` : chars.join(""));
}

function chalkBox(x, y, w, h, title, sub = "", tone = "chalk", dashed = false, bigNum = null) {
  const col = CHALK_STROKE[tone] || CHALK_STROKE.chalk;
  const dash = dashed ? ' stroke-dasharray="6 4"' : "";
  const cx = x + w / 2;
  const maxChars = Math.max(8, Math.floor((w - 16) / 7.4));
  const body =
    bigNum !== null
      ? `<text x="${cx}" y="${y + 30}" text-anchor="middle" fill="${col}" font-family="Kalam, cursive" font-size="24" font-weight="700">${esc(bigNum)}</text>
         <text x="${cx}" y="${y + 50}" text-anchor="middle" fill="#f1ede3" font-size="13" font-weight="700">${clipText(title, maxChars)}</text>
         ${sub ? `<text x="${cx}" y="${y + 66}" text-anchor="middle" fill="#d3dcd6" font-size="11.5">${clipText(sub, maxChars + 2)}</text>` : ""}`
      : `<text x="${cx}" y="${y + (sub ? 29 : 38)}" text-anchor="middle" fill="${col}" font-family="Kalam, cursive" font-size="15" font-weight="700">${clipText(title, maxChars)}</text>
         ${sub ? `<text x="${cx}" y="${y + 50}" text-anchor="middle" fill="#e6ece8" font-size="12.5">${clipText(sub, maxChars + 2)}</text>` : ""}`;
  return `<g>
    <rect x="${x + 1.5}" y="${y + 1.5}" width="${w}" height="${h}" rx="9" fill="none" stroke="${col}" stroke-opacity="0.26" stroke-width="1.4"${dash}/>
    <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="9" fill="rgba(255,255,255,0.03)" stroke="${col}" stroke-width="2.2"${dash}/>
    ${body}
  </g>`;
}

function chalkLink(x1, y1, x2, y2, proven = true) {
  if (!proven) {
    const mx = (x1 + x2) / 2;
    const my = (y1 + y2) / 2;
    return `<g aria-hidden="true" stroke="#b9c4be" stroke-width="1.8" stroke-linecap="round">
      <line x1="${mx - 5}" y1="${my - 5}" x2="${mx + 5}" y2="${my + 5}"/><line x1="${mx + 5}" y1="${my - 5}" x2="${mx - 5}" y2="${my + 5}"/>
    </g>`;
  }
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len;
  const uy = dy / len;
  const px = -uy * 5;
  const py = ux * 5;
  const bx = x2 - ux * 7;
  const by = y2 - uy * 7;
  return `<g aria-hidden="true" fill="none" stroke="#f3df86" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
    <path d="M${x1} ${y1} L${x2} ${y2}"/><path d="M${bx + px} ${by + py} L${x2} ${y2} L${bx - px} ${by - py}"/>
  </g>`;
}

function chalkPic(kind, tag, aria, svgInner, captionHtml) {
  return `<figure class="ov-chalk-pic" data-pic="${kind}">
    <div class="ov-chalk-frame">
      <span class="ov-chalk-tag">${esc(tag)}</span>
      <svg viewBox="0 0 360 184" role="img" aria-label="${esc(aria)}">${svgInner}</svg>
    </div>
    <figcaption class="ov-chalk-cap">${captionHtml}</figcaption>
  </figure>`;
}

function fmtNames(items, fallback) {
  const clean = strings(items);
  return clean.length ? clean.map(esc).join(", ") : esc(fallback);
}

/** Two chalk pictures per question (`#9294`): Picture 1 (the path data takes) and Picture 2 (the answer drawn simply), strictly from parsed facts (`D-002`). */
export function renderQuestionVisual(q) {
  const c = q?.counts;
  const p = q?.path && typeof q.path === "object" ? q.path : {};
  const namedKeys = strings(p.keys).length ? strings(p.keys) : strings(q?.named_keys);

  if (q?.id === "secrets" && (c || namedKeys.length)) {
    const total = c?.total ?? namedKeys.length;
    const namedCount = c?.named_keys ?? strings(q?.named_keys).length ?? namedKeys.length;
    const dyn = c?.dynamic_keys ?? 0;
    const boxCount = list(q.box_ids).length;
    const entries = strings(p.entries);
    const boxes = strings(p.boxes);
    const leadKey = typeof p.lead_key === "string" && p.lead_key ? p.lead_key : namedKeys[0] || (dyn ? `${dyn} dynamic` : "env key");
    const leadHow = typeof p.lead_how === "string" && p.lead_how ? p.lead_how : "read";
    const mutates = ["set", "default", "write", "remove"].includes(leadHow);
    const howVerb = { check: "checks", remove: "removes", default: "defaults", set: "sets", write: "updates", read: "reads" }[leadHow] || "reads";
    const envConnector =
      leadHow === "check"
        ? `<line x1="165" y1="48" x2="195" y2="48" stroke="#a9cff2" stroke-width="2.1" stroke-dasharray="4 3"/>`
        : mutates
          ? chalkLink(195, 48, 165, 48, true)
          : chalkLink(165, 48, 195, 48, true);
    const pic1Svg = total
      ? `${chalkBox(10, 14, 152, 68, "OS / .env", leadKey, "yellow")}
         ${envConnector}
         ${chalkBox(198, 14, 152, 68, boxCount <= 1 ? "Code box" : `1 of ${boxCount} boxes`, `${howVerb} · ${boxes[0] || "code"}`, "blue")}
         ${chalkLink(180, 108, 250, 84, entries.length > 0)}
         ${chalkBox(60, 110, 240, 64, entries.length ? "Reached from entry" : "No proven entry path", entries[0] || "not reached from entry", entries.length ? "chalk" : "muted", !entries.length)}`
      : `${chalkBox(10, 48, 152, 88, "OS / .env", "0 recognized", "muted", true)}
         ${chalkLink(166, 92, 194, 92, false)}
         ${chalkBox(198, 48, 152, 88, "Charted code", "0 matched", "chalk")}`;
    const moreNamed = Math.max(0, namedCount - namedKeys.length);
    const keyDesc = namedKeys.length
      ? `${fmtNames(namedKeys, "")}${moreNamed ? `, +${moreNamed} more named` : ""}${dyn ? `, +${dyn} dynamic` : ""}`
      : `${dyn} dynamic`;
    const leadStep = boxes.length
      ? entries.length
        ? `Proven example: ${esc(entries[0])} &rarr; ${esc(boxes[0])} (${esc(howVerb)} ${esc(leadKey)}). `
        : `Example box: ${esc(boxes[0])} (${esc(howVerb)} ${esc(leadKey)}; no proven entry path). `
      : "";
    const pic1Cap = total
      ? `${leadStep}Keys (${keyDesc}) across ${fmtNames(boxes, plural(boxCount, "box", "boxes"))}.`
      : `0 recognized environment accesses matched across charted code.`;
    const pic2Svg = `
      ${chalkBox(10, 22, 156, 140, "Named env keys", namedKeys[0] || (total ? "dynamic keys" : "none matched"), "blue", !namedCount, namedCount)}
      <line x1="180" y1="16" x2="180" y2="168" stroke="#b9c4be" stroke-width="1.8" stroke-dasharray="5 5"/>
      ${chalkBox(194, 22, 156, 140, total === 1 ? "Env access" : "Env accesses", plural(boxCount, "marked box", "marked boxes"), "yellow", !total, total)}`;
    const pic2Cap = `${total} recognized environment ${total === 1 ? "access" : "accesses"} (${namedCount} named${dyn ? `, ${dyn} dynamic` : ""}) across ${plural(boxCount, "marked box", "marked boxes")}.`;
    const rawKeys = strings(q?.named_keys);
    const chips = rawKeys.length || dyn
      ? `<div class="ov-key-chips">${rawKeys.map((k) => `<span class="ov-key-chip mono">${esc(k)}</span>`).join("")}${dyn ? `<span class="ov-key-chip">+${dyn} dynamic</span>` : ""}</div>`
      : "";
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures from your code</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "The path environment settings take", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Environment accesses drawn simply", pic2Svg, pic2Cap)}
      </div>
      ${chips}
    </section>`;
  }

  if (q?.id === "network_failures" && c) {
    const total = c.total ?? 0;
    const entries = strings(p.entries);
    const boxes = strings(p.boxes);
    const targets = strings(p.targets);
    const pic1Svg = total
      ? `${chalkBox(10, 14, 152, 68, entries.length ? "Entry door" : "No proven entry", entries[0] || "unreached caller", entries.length ? "chalk" : "muted", !entries.length)}
         ${chalkLink(165, 48, 195, 48, entries.length > 0)}
         ${chalkBox(198, 14, 152, 68, total === 1 ? "1 outbound call" : `1 of ${total} calls`, boxes[0] || "caller", "blue")}
         ${chalkLink(274, 84, 230, 108, true)}
         ${chalkBox(60, 110, 240, 64, "Outside target", targets[0] || "network / command", "yellow")}`
      : `${chalkBox(10, 48, 152, 88, "Charted code", "0 matched", "chalk")}
         ${chalkLink(166, 92, 194, 92, false)}
         ${chalkBox(198, 48, 152, 88, "Network / shell", "0 recognized", "muted", true)}`;
    const leadNet =
      boxes.length && targets.length
        ? entries.length
          ? `Proven example: ${esc(entries[0])} &rarr; ${esc(boxes[0])} &rarr; ${esc(targets[0])}. `
          : `Proven call: ${esc(boxes[0])} &rarr; ${esc(targets[0])} (no proven entry path). `
        : "";
    const pic1Cap = total
      ? `${leadNet}Callers (${fmtNames(boxes, "marked below")}); targets (${fmtNames(targets, "outside")}); entries (${fmtNames(entries, "none proven")}).`
      : `0 recognized HTTP, socket, or subprocess calls matched in the functions read.`;
    const pic2Svg = `
      ${chalkBox(10, 12, 164, 76, "Inside a try block", "wrapped in try", "blue", false, c.caught ?? 0)}
      ${chalkBox(186, 12, 164, 76, "No local try block", "rises to caller", "yellow", false, c.uncaught ?? 0)}
      ${chalkBox(58, 100, 244, 74, "No timeout set", c.unknown_catch ? `${c.unknown_catch} try unproven` : "proven missing or None", (c.no_timeout ?? 0) ? "yellow" : "muted", !(c.no_timeout ?? 0), c.no_timeout ?? 0)}`;
    const unk = c.unknown_catch ? ` ${plural(c.unknown_catch, "call has", "calls have")} no static try/catch proof.` : "";
    const pic2Cap = `${c.caught ?? 0} inside a try block, ${c.uncaught ?? 0} with no local try block, ${c.no_timeout ?? 0} proven missing/None timeout.${esc(unk)}`;
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures across ${plural(total, "outbound call", "outbound calls")}</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "The path outbound calls take", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Outbound call safety drawn simply", pic2Svg, pic2Cap)}
      </div>
    </section>`;
  }

  if (q?.id === "data_and_writes" && c) {
    const entries = strings(p.entries);
    const inputs = strings(p.inputs);
    const writes = strings(p.writes);
    const models = strings(p.models);
    const inEntry = typeof p.input_entry === "string" ? p.input_entry : "";
    const wrEntry = typeof p.write_entry === "string" ? p.write_entry : "";
    const moEntry = typeof p.model_entry === "string" ? p.model_entry : "";
    const toIn = Boolean(inEntry);
    const toWr = Boolean(wrEntry);
    const toMo = Boolean(moEntry);
    const wrCount = c.write_boxes ?? 0;
    const moCount = c.model_boxes ?? 0;
    const entrySub = entries.length === 1 ? entries[0] : `${c.entry_components ?? 0} entry components`;
    const laneSub = (from, arr) => (from && arr[0] ? `${from} → ${arr[0]}` : arr[0] ? `${arr[0]} (unreached)` : "none marked");
    const pic1Svg = `
      ${chalkBox(10, 44, 128, 96, plural(c.entry_components ?? 0, "front door", "front doors"), entrySub, "blue", !(c.entry_components ?? 0))}
      ${chalkLink(141, 72, 174, 36, toIn)}
      ${chalkLink(141, 92, 174, 92, toWr)}
      ${chalkLink(141, 112, 174, 148, toMo)}
      ${chalkBox(178, 8, 172, 50, `Inputs (${c.input_boxes ?? 0})`, laneSub(inEntry, inputs), toIn ? "chalk" : "muted", !toIn)}
      ${chalkBox(178, 67, 172, 50, `Writes (${wrCount})`, laneSub(wrEntry, writes), toWr ? "yellow" : "muted", !toWr)}
      ${chalkBox(178, 126, 172, 50, `AI SDK (${moCount})`, laneSub(moEntry, models), toMo ? "blue" : "muted", !toMo)}`;
    const provenPairs = [
      toIn && inputs[0] && `${esc(inEntry)} &rarr; ${esc(inputs[0])}`,
      toWr && writes[0] && `${esc(wrEntry)} &rarr; ${esc(writes[0])}`,
      toMo && models[0] && `${esc(moEntry)} &rarr; ${esc(models[0])}`,
    ].filter(Boolean);
    const pic1Cap = `Proven call paths: ${provenPairs.length ? provenPairs.join(", ") : "none"}. Front doors (${fmtNames(entries, "none")}); marked inputs (${fmtNames(inputs, "none")}); writes (${fmtNames(writes, "none")}); AI SDK (${fmtNames(models, "none")}).`;
    const pic2Svg = `
      ${chalkBox(10, 12, 164, 76, "Front doors", `${c.input_boxes ?? 0} input reads`, "blue", false, c.entry_components ?? 0)}
      ${chalkBox(186, 12, 164, 76, wrCount === 1 ? "Write-marked box" : "Write-marked boxes", writes[0] || "files, storage, cookies", "yellow", !wrCount, wrCount)}
      ${chalkBox(58, 100, 244, 74, moCount === 1 ? "Calls an AI model" : "Call an AI model", models[0] || "marked below", moCount ? "blue" : "muted", !moCount, moCount)}`;
    const pic2Cap = `Front doors: ${c.entry_components ?? 0}. ${wrCount === 1 ? "Write-marked function (files, browser storage, or cookies)" : "Write-marked functions (files, browser storage, or cookies)"}: ${wrCount}. ${moCount === 1 ? "Function that calls an AI model" : "Functions that call an AI model"}: ${moCount}.`;
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures: what comes in, what goes out</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "Proven paths from front doors to inputs, writes, and AI models", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Front doors, file writes, and AI calls drawn simply", pic2Svg, pic2Cap)}
      </div>
    </section>`;
  }

  if (q?.id === "libraries" && c) {
    const manifests = strings(p.manifests).length ? strings(p.manifests) : strings(q.manifests_read);
    const runtimeNames = strings(p.runtime_names);
    const devNames = strings(p.dev_names);
    const runCount = c.runtime ?? 0;
    const devCount = c.dev ?? 0;
    const pic1Svg = `
      ${chalkBox(10, 48, 134, 88, manifests.length > 1 ? `${manifests.length} manifests` : "Manifests", manifests.join(" + ") || "none found", manifests.length ? "chalk" : "muted", !manifests.length)}
      ${chalkLink(147, 76, 180, 48, manifests.length > 0 && runCount > 0)}
      ${chalkLink(147, 108, 180, 136, manifests.length > 0 && devCount > 0)}
      ${chalkBox(184, 16, 166, 66, `Runtime (${runCount})`, runtimeNames[0] || "none declared", runCount ? "blue" : "muted", !runCount)}
      ${chalkBox(184, 102, 166, 66, `Workbench (${devCount})`, devNames[0] || "none declared", devCount ? "yellow" : "muted", !devCount)}`;
    const pic1Cap = `Declared in ${fmtNames(manifests, "no manifest")} &rarr; runtime (${fmtNames(runtimeNames, `${runCount} packages`)}) and dev (${fmtNames(devNames, `${devCount} packages`)}).`;
    const pic2Svg = `
      ${chalkBox(10, 22, 164, 140, "Shipped in the app", "Needed while running", "blue", !runCount, runCount)}
      ${chalkBox(186, 22, 164, 140, "Workbench tools", "Dev, lint & test only", "yellow", !devCount, devCount)}`;
    const unreadParts = [
      (c.unreadable_manifests ?? 0) > 0 && plural(c.unreadable_manifests, "unreadable manifest", "unreadable manifests"),
      (c.not_read_declarations ?? 0) > 0 && plural(c.not_read_declarations, "unread declaration", "unread declarations"),
    ].filter(Boolean);
    const unreadLib = unreadParts.length ? ` (${unreadParts.join(", ")})` : "";
    const pic2Cap = `${runCount} runtime ${runCount === 1 ? "library ships" : "libraries ship"} in the app; ${devCount} ${devCount === 1 ? "stays" : "stay"} on the workbench${esc(unreadLib)}.`;
    const allPkgs = list(q.items);
    const pkgs = allPkgs.slice(0, 8);
    const morePkgs = allPkgs.length - pkgs.length;
    const shelf = pkgs.length
      ? `<div class="ov-lib-mini-grid">${pkgs
          .map((pkg) => {
            const badge = pkg.dev ? `<span class="ov-tag-dev">dev</span>` : `<span class="ov-tag-runtime">runtime</span>`;
            const sum = typeof pkg.summary === "string" && pkg.summary.trim() ? `<span class="ov-stat-sub">${esc(pkg.summary.trim())}</span>` : "";
            return `<div class="ov-lib-mini"><div class="ov-pkg-top"><strong class="mono">${esc(pkg.name)}</strong>${badge}</div>${sum}</div>`;
          })
          .join("")}${morePkgs > 0 ? `<div class="ov-lib-mini"><span class="ov-stat-sub">+${morePkgs} more</span></div>` : ""}</div>`
      : "";
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures of declared libraries</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "How manifests split into runtime and dev packages", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Runtime vs workbench packages drawn simply", pic2Svg, pic2Cap)}
      </div>
      ${shelf}
    </section>`;
  }

  if (q?.id === "architecture" && c) {
    const compCount = c.components ?? 0;
    const shCount = c.shared_files ?? 0;
    const unrCount = c.no_path_found ?? 0;
    const entryNames = strings(p.entry_names);
    const sharedNames = strings(p.shared_names);
    const unreachedNames = strings(p.unreached_names);
    const pic1Svg = `
      ${chalkBox(10, 14, 152, 68, compCount === 1 ? "1 component" : shCount ? `1 of ${compCount} parts` : `${compCount} components`, entryNames[0] || "0 front doors", "blue", !compCount)}
      ${chalkLink(165, 48, 195, 48, compCount > 0 && shCount > 0)}
      ${chalkBox(198, 14, 152, 68, shCount === 1 ? "1 shared file" : shCount ? `1 of ${shCount} shared` : "0 shared", sharedNames[0] || "none shared", "yellow", !shCount)}
      <line x1="16" y1="96" x2="344" y2="96" stroke="#b9c4be" stroke-width="1.6" stroke-dasharray="5 5"/>
      ${chalkBox(52, 110, 256, 64, `${unrCount} no proven entry path`, unreachedNames[0] || "0 unreached boxes", "muted", true)}`;
    const shPair = compCount > 0 && shCount > 0 && entryNames[0] && sharedNames[0] ? `Proven shared link: ${esc(entryNames[0])} &rarr; ${esc(sharedNames[0])}. ` : "";
    const pic1Cap = `${shPair}Components (${fmtNames(entryNames, `${compCount} total`)}); shared files (${fmtNames(sharedNames, "none")}); separate island with no static path (${fmtNames(unreachedNames, `${unrCount} boxes`)}).`;
    const pic2Svg = `
      ${chalkBox(10, 12, 164, 76, "Main components", `${c.files ?? 0} files · ${c.boxes ?? 0} boxes`, "blue", !compCount, compCount)}
      ${chalkBox(186, 12, 164, 76, "Shared helper files", "Used by 2+ components", "yellow", !shCount, shCount)}
      ${chalkBox(58, 100, 244, 74, "No proven entry path", "Ask your coding agent", "muted", true, unrCount)}`;
    const pic2Cap = `${compCount} main components, ${shCount} shared helper files, and ${unrCount} boxes with no proven entry path.`;
    return `<section class="ov-visual-card" aria-label="Visual summary">
      <h3 class="ov-visual-title">Chalk pictures of your project map</h3>
      <div class="ov-chalk-pics">
        ${chalkPic("path", "Picture 1 · The path the data takes", "How entry components reach shared files vs unreached boxes", pic1Svg, pic1Cap)}
        ${chalkPic("simple", "Picture 2 · The answer drawn simply", "Project components, shared helpers, and unreached boxes drawn simply", pic2Svg, pic2Cap)}
      </div>
    </section>`;
  }

  return "";
}

// The explain and teach-back cards for question `q`, side-by-side on desktop and stacked on mobile.
function renderTeacher(q, talk = {}, mode = "vibe", answer = "") {
  return `<section class="ov-teacher" aria-label="Learn this">
    <div class="ov-teach-box">
      <div class="ov-teach-head">${BUBBLE_SVG}<h3>Hear it another way</h3></div>
      <div class="ov-teach-controls">
        <button type="button" data-action="explain" data-question="${esc(q.id)}">Explain it a different way</button>
      </div>
      ${renderLesson(talk.lesson)}
    </div>
    <div class="ov-teach-box">
      <div class="ov-teach-head">${PENCIL_SVG}<h3>Practice your answer</h3></div>
      <label for="ov-teach-back">Now explain it in your own words</label>
      <textarea id="ov-teach-back" name="teach_back" rows="3" maxlength="4000" placeholder="Write 1–2 sentences as if someone just asked you how this part works…">${esc(
        talk.text || ""
      )}</textarea>
      <button type="button" data-action="teach-back" data-question="${esc(q.id)}">Check my explanation</button>
      ${renderCheck(talk.check, answer)}
    </div>
  </section>`;
}

// The packet's language name for each component set the page switches between.
const LANGUAGES = { py: "python", js: "javascript" };
const LANGUAGE_LABELS = { python: "Python", javascript: "JavaScript / TypeScript" };

/** The id of the lesson (#9295) for the component or shared helper file `state` has open, or null. */
export function lessonId(state) {
  const language = LANGUAGES[state?.section];
  if (!language || state.question || state.file) return null;
  if (state.component && state.pair) return pairId(language, state.component, state.pair);
  if (state.component) return `component:${language}:${state.component}`;
  if (state.shared) return `shared:${language}:${state.shared}`;
  return null;
}

function findLesson(teach, state) {
  const id = lessonId(state);
  return id ? list(teach?.lessons).find((item) => item?.id === id) : undefined;
}

/** The id teach.pair_lesson takes for how component `a` of `language` and `other` work together (#9296);
 * `other` is "<language>:<name>", as the picker's option values hold it, since the two may differ in language. */
export function pairId(language, a, other) {
  return `pair:${language}:${a}|${other}`;
}

// The other component's name in a picker value "<language>:<name>".
const pairName = (other) => String(other).replace(/^[a-z]+:/, "");

const WALK_NOTE = `<p class="ov-card-meta">Each step is a call written in the step before it; a call inside an if, or in a callback such as a click handler, may not run every time.</p>`;

function walkSteps(steps) {
  return `<ol class="ov-walk-steps">${steps.map((step) => `<li>${esc(step.text)}</li>`).join("")}</ol>`;
}

// The chalkboard a lesson opens with: the question someone asks and the answer from the code.
function lessonBoard(lesson, answer, mode, tag) {
  return `<figure class="ov-board">
      <p class="ov-board-eyebrow">When someone asks you:</p>
      <h2>“${esc(lesson.question)}”</h2>
      <span class="ov-board-tag">${mode === "pro" ? "Pro summary" : tag}</span>
      ${renderChalkAnswer(answer, mode)}
    </figure>`;
}

// Pick a second component to see how the open one works with it (#9296).
function renderPairPicker(lesson, others) {
  if (lesson.kind !== "component" || !others.length) return "";
  return `<div class="ov-pair-pick">
      <h3 class="ov-section-head">How it works with another part</h3>
      <label for="ov-pair-with">Pick another part of your program</label>
      <select id="ov-pair-with" name="pair_with">${others.map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("")}</select>
      <button type="button" data-action="pair">Show the path between them</button>
    </div>`;
}

/** One component's lesson (#9295): what it is for, one real action walked call by call, and the two teacher boxes;
 * `others` are the components it can be paired with, as {value: "<language>:<name>", label} (#9296). */
export function renderComponentLesson(lesson, talk = {}, mode = "vibe", others = []) {
  if (!lesson || typeof lesson.id !== "string") return "";
  const answer = mode === "pro" ? lesson.pro_summary || lesson.vibe_summary : lesson.vibe_summary;
  const steps = list(lesson.walk).filter((step) => typeof step?.text === "string");
  const walk = steps.length
    ? `${WALK_NOTE}${walkSteps(steps)}`
    : `<p class="ov-empty">Meet Your Code has no step-by-step walk into this part: its code is reached in a way the walk does not follow, such as loading a file, building a class or rendering a page.</p>`;
  return `<section class="ov-component-lesson" aria-label="Lesson">
    ${lessonBoard(lesson, answer, mode, "What its code does")}
    <div class="ov-walk">
      <h3 class="ov-section-head">One real action, step by step</h3>
      ${walk}
    </div>
    ${renderPairPicker(lesson, list(others))}
    ${renderTeacher(lesson, talk, mode, answer)}
  </section>`;
}

/** How two components work together (#9296): where they meet, each one's parsed path there, and the teacher boxes. */
export function renderPairLesson(pair, talk = {}, mode = "vibe") {
  if (!pair) return "";
  if (pair.error) return `<p class="ov-error" role="alert">Could not find the path: ${esc(pair.error)}</p>`;
  if (pair.pending || typeof pair.id !== "string") return `<p class="ov-card-meta" role="status">Finding the path…</p>`;
  const answer = mode === "pro" ? pair.pro_summary || pair.vibe_summary : pair.vibe_summary;
  const sides = list(pair.sides)
    .map((side) => {
      const steps = list(side?.walk).filter((step) => typeof step?.text === "string");
      const body = steps.length
        ? walkSteps(steps)
        : `<p class="ov-empty">No step-by-step path from ${esc(side?.part)}: it reaches ${esc(pair.meet)} in a way the walk does not follow, such as loading the file.</p>`;
      return `<div class="ov-walk"><h3 class="ov-section-head">From ${esc(side?.part)} to ${esc(pair.meet)}</h3>${body}</div>`;
    })
    .join("");
  return `<section class="ov-component-lesson" aria-label="Lesson">
    ${lessonBoard(pair, answer, mode, "What the code shows")}
    ${sides ? `${WALK_NOTE}${sides}` : ""}
    ${renderTeacher(pair, talk, mode, answer)}
  </section>`;
}

const SECTION_OF = { python: "py", javascript: "js" };

/** The keys "<kind>:<language>:<name>" of the components and shared helper files a merge changed (#9326). */
function changedParts(changes) {
  return new Set(list(changes?.parts).filter((p) => typeof p?.name === "string").map((p) => `${p.kind}:${p.language}:${p.name}`));
}

export const CHANGES_TITLE = "What changed in this merge";

// The known limit of the marks (changes.py): a few uncommitted setup edits are not checked.
export const MARKS_NOTE = "Marked from the files git says changed; uncommitted setup edits can throw this off.";

// Why the server named no parts: the overview was not drawn from the merge's own code (#9326).
const DRAWN_NOTE = {
  other_commit: "This overview was drawn from a different commit than the merge's last one, so which parts it changed is not shown; its files are listed below.",
  uncommitted: "This overview was drawn while the folder had uncommitted changes to its code, so which parts the merge changed is not shown; its files are listed below.",
};

/** The merge's lesson, at the top of the first screen (#9326): its commits, then the parts it changed, each opening
 * its own lesson, then changed files in no part and deleted files. "" when the page was opened without a merge. */
export function renderChanges(changes, data = {}) {
  if (!changes) return "";
  const head = `<h2 class="ov-section-head">${esc(CHANGES_TITLE)}</h2>`;
  if (changes.error) {
    return `<section class="ov-changes" aria-label="${esc(CHANGES_TITLE)}">${head}
      <p class="ov-error" role="alert">Could not read what this merge changed: ${esc(changes.error)}</p></section>`;
  }
  const commits = strings(changes.commits);
  const unplaced = DRAWN_NOTE[changes.drawn];
  const total = Number.isInteger(changes.commit_count) ? changes.commit_count : commits.length;
  const parts = list(changes.parts).filter((p) => typeof p?.name === "string" && SECTION_OF[p.language]);
  // Name the language only when the merge changed parts in both.
  const both = new Set(parts.map((p) => p.language)).size > 1;
  const cards = parts
    .map((p) => {
      const files = strings(p.files);
      const shared = p.kind === "shared";
      const lang = both ? ` (${LANGUAGE_LABELS[p.language] || p.language})` : "";
      // A shared helper's card is titled by its short name, as on the Shared helpers tab.
      const info = data?.[p.language === "python" ? "components" : "js_components"];
      const title = shared ? list(info?.shared).find((x) => (x.file || x.name) === p.name)?.name || p.name : p.name;
      return `<button type="button" class="ov-card ov-changed" data-action="open-changed" data-section="${esc(SECTION_OF[p.language])}" data-kind="${esc(p.kind)}" data-name="${esc(p.name)}">
          <div class="ov-card-head"><span class="ov-card-title${shared ? " mono" : ""}">${esc(title + lang)}</span>${
            shared ? `<span class="ov-kind-badge ov-kind-shared">shared</span>` : ""
          }</div>
          <div class="ov-card-meta">${esc(plural(files.length, "file", "files"))} changed: <span class="mono ov-path">${files.map(esc).join(", ")}</span></div>
          <div class="ov-card-meta">Open its lesson &rarr;</div>
        </button>`;
    })
    .join("");
  const named = (title, items) =>
    items.length
      ? `<h3 class="ov-changes-sub">${esc(title)}</h3><ul class="ov-changes-files">${items.map((f) => `<li class="mono">${esc(f)}</li>`).join("")}</ul>`
      : "";
  const more = total > commits.length ? `<li>+${esc(total - commits.length)} more</li>` : "";
  return `<section class="ov-changes" aria-label="${esc(CHANGES_TITLE)}">
    ${head}
    ${cards ? `<p class="ov-card-meta">${esc(MARKS_NOTE)}</p>` : ""}
    ${unplaced ? `<p class="ov-notice" role="alert">${esc(unplaced)}</p>` : ""}
    ${commits.length ? `<ul class="ov-changes-commits">${commits.map((c) => `<li>${esc(c)}</li>`).join("")}${more}</ul>` : ""}
    ${cards ? `<h3 class="ov-changes-sub">Parts of your program it changed</h3><div class="ov-grid">${cards}</div>` : unplaced ? "" : `<p class="ov-empty">It changed no charted part of your program.</p>`}
    ${named(unplaced ? "Changed files" : "Changed files in no part", strings(changes.outside))}
    ${named("Deleted files", strings(changes.deleted))}
  </section>`;
}

// One question opened: its chalkboard answer, dual-coded visual diagram, concept card, teacher cards, and marked code.
function renderQuestion(q, boxes, talk, mode = "vibe") {
  const ids = [...new Set(list(q.box_ids))].filter((id) => boxes[id]);
  const shownIds = ids.slice(0, CARDS_SHOWN);
  const more =
    ids.length > shownIds.length
      ? `<p class="ov-card-meta">Showing ${shownIds.length} of ${ids.length}. All ${ids.length} stay marked as you walk the components.</p>`
      : "";
  const cards = ids.length
    ? `<h3 class="ov-section-head">Where this is in your code</h3>${more}
       <div class="ov-fn-list">${shownIds.map((id) => renderFunctionCard(boxes[id], boxes, "", mode)).join("")}</div>`
    : `<p class="ov-empty">No function or class Meet Your Code read is part of this answer.</p>`;
  const answer = mode === "pro" ? q.pro_summary || q.vibe_summary : q.vibe_summary;
  const conceptHtml =
    mode === "pro"
      ? ""
      : `<div class="ov-concept-card">${questionIcon(q.id)}<p class="ov-concept"><strong>The idea:</strong> ${esc(q.concept)}</p></div>`;
  return `
    ${back(`<strong>${esc(QUESTIONS_TITLE)}</strong>`)}
    <figure class="ov-board">
      <p class="ov-board-eyebrow">When someone asks you:</p>
      <h2>“${esc(q.question)}”</h2>
      <span class="ov-board-tag">${mode === "pro" ? "Pro summary" : "What your code does"}</span>
      ${renderChalkAnswer(answer, mode)}
    </figure>
    ${renderQuestionVisual(q)}
    ${conceptHtml}
    ${renderTeacher(q, talk, mode, answer)}
    ${cards}
  `;
}

// Dispatch the main column view according to the current navigation `state`.
function renderMain(data, state, teach, talk, changes = undefined) {
  const question = state.question && list(teach?.questions).find((q) => q?.id === state.question);
  if (question) return renderQuestion(question, data?.boxes && typeof data.boxes === "object" ? data.boxes : {}, talk?.[question.id], state.mode);
  const found = sections(data);
  const section = found.find((s) => s.key === state.section);
  if (!section) return `<p class="ov-empty">No components were charted.</p>`;
  const info = section.info;
  const boxes = data?.boxes && typeof data.boxes === "object" ? data.boxes : {};
  const comp = state.component && list(info.components).find((c) => c.name === state.component);
  if (comp && state.pair) {
    const talked = talk?.[lessonId(state)] || {};
    const pair = talked.pair;
    // The boxes each claim is tied to, as cards: the walks' steps, where they meet, the functions called there.
    const ids = [...new Set(list(pair?.box_ids))].filter((id) => boxes[id]);
    const cards = ids.length
      ? `<h3 class="ov-section-head">Where this is in your code</h3>
         <div class="ov-fn-list">${ids.map((id) => renderFunctionCard(boxes[id], boxes, "", state.mode)).join("")}</div>`
      : "";
    return `${back(`${esc(comp.name)} / <strong>with ${esc(pairName(state.pair))}</strong>`)}${renderPairLesson(pair, talked, state.mode)}${pair?.id ? cards : ""}`;
  }
  // Only components with a lesson in the packet can be paired: the pair is built from the packet. One of
  // another language can be picked too; its lesson says plainly that no parsed path joins them.
  const language = LANGUAGES[state.section];
  const others = list(teach?.lessons)
    .filter((x) => x?.kind === "component" && typeof x.name === "string" && !(x.language === language && x.name === state.component))
    .map((x) => ({ value: `${x.language}:${x.name}`, label: x.language === language ? x.name : `${x.name} (${LANGUAGE_LABELS[x.language] || x.language})` }));
  const lesson = renderComponentLesson(findLesson(teach, state), talk?.[lessonId(state)], state.mode, others);
  if (comp) return renderComponent(comp, boxes, state, lesson);
  const shared = state.shared && list(info.shared).find((s) => (s.file || s.name) === state.shared);
  if (shared) return renderShared(shared, boxes, state.mode, lesson);
  const changed = changedParts(changes);
  if (!state.tab) return renderGroups(found, section, changed);
  const tabs = `${back(`<strong>${esc(tabLabel(state.tab))}</strong>`)}${renderTabs(found, section, state)}`;
  if (state.tab === "shared") {
    const hit = (s) => changed.has(`shared:${language}:${s.file || s.name}`);
    const items = list(info.shared).slice().sort((a, b) => hit(b) - hit(a));
    const body = items.length
      ? `<div class="ov-grid">${items
          .map(
            (s) => `
              <button type="button" class="${hit(s) ? "ov-card ov-changed" : "ov-card"}" data-action="open-shared" data-shared="${esc(s.file || s.name)}">
                <div class="ov-card-head">
                  <span class="ov-card-title mono">${esc(s.name)}</span>
                  ${hit(s) ? `<span class="ov-changed-badge">changed</span>` : ""}
                  <span class="ov-kind-badge ov-kind-shared">shared</span>
                </div>
                <div class="ov-card-meta">${esc(plural(list(s.members).length, "helper", "helpers"))}</div>
                <div class="ov-card-meta">Used by: ${esc(list(s.used_by).join(", "))}</div>
              </button>
            `
          )
          .join("")}</div>`
      : `<p class="ov-empty">No helpers shared across multiple components.</p>`;
    return `${tabs}${body}`;
  }
  if (state.tab === "no_path_found") return `${tabs}${renderNoPath(info, boxes, state.mode)}`;
  const isChanged = (name) => changed.has(`component:${language}:${name}`);
  return `${tabs}${renderGroup(info, boxes, String(state.tab).replace(/^group:/, ""), isChanged)}`;
}

/** Build the default top-level navigation state for `data` (selecting the first available language section). */
export function initialState(data, section = sections(data)[0]?.key ?? null) {
  return { section, tab: null, component: null, shared: null, pair: null, file: null, question: null, mode: "vibe" };
}

/** Render the full project overview HTML (header, main drill-down view, questions rail, and packages sidebar). */
export function renderOverview(data, state = initialState(data), teach = undefined, lit = new Set(), talk = {}, changes = undefined) {
  const marked = new Set([...lit].map((id) => esc(id)));
  // The merge's lesson leads the first screen, above the questions at every width (#9326).
  const home = !state?.question && !state?.component && !state?.shared && !state?.tab;
  const questionsHtml = renderQuestions(teach, state);
  const layoutAttrs = [
    questionsHtml ? "" : ' data-no-questions="true"',
    state?.question ? ' data-question-open="true"' : "",
  ].join("");
  return light(`
    ${renderHeader(data)}
    ${home ? renderChanges(changes, data) : ""}
    <div class="ov-layout"${layoutAttrs}>
      <main class="ov-main">${renderMain(data, state, teach, talk, changes)}</main>
      ${questionsHtml}
      ${renderPackages(data?.packages, data?.packages_unreadable, data?.packages_read, data?.packages_not_read)}
    </div>
  `, marked);
}

// Mark the function cards whose (escaped) box id is in `marked`, wherever they are drawn.
function light(html, marked) {
  if (!marked.size) return html;
  return html.replace(/class="ov-fn-card" data-box-id="([^"]*)"/g, (whole, id) =>
    marked.has(id) ? `class="ov-fn-card ov-lit" data-box-id="${id}"` : whole
  );
}

/** The box ids a chosen question points at, to light up wherever their cards are drawn. */
export function litBoxes(teach, state) {
  const q = state.question && list(teach?.questions).find((item) => item?.id === state.question);
  return new Set(list(q?.box_ids));
}

/** POST one teacher request; resolves to its JSON, or {error} with the server's reason. */
export async function postTeacher(body) {
  try {
    const response = await fetch("/teacher", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const said = await response.json().catch(() => null);
    if (!response.ok) {
      const why = typeof said?.error === "string" && said.error ? said.error : `Server returned HTTP ${response.status}`;
      return { error: why };
    }
    return said && typeof said === "object" ? said : { error: "the server sent no answer" };
  } catch (err) {
    return { error: String(err?.message || err) };
  }
}

/** Mount the interactive overview page into DOM element `root` and wire click navigation over `data`. */
export function createApp(root, data, teach = undefined, post = postTeacher, modes = modeStore, changes = undefined) {
  let state = { ...initialState(data), mode: modes.get() };
  let lit = new Set(); // stays lit after Back, so the boxes are still marked while walking the components
  const talk = {}; // per question: chosen style, typed text, latest lesson and check

  let shown = null; // the question or component lesson whose form is on the page now

  const field = (name) => root.querySelector?.(`[name="${name}"]`)?.value;

  // Keep what the user typed before the page is rebuilt, so no redraw loses it.
  function save() {
    if (!shown) return;
    const text = field("teach_back");
    if (text !== undefined) talk[shown] = { ...talk[shown], text };
  }

  function draw() {
    save();
    root.innerHTML = renderOverview(data, state, teach, lit, talk, changes);
    shown = state.question || lessonId(state);
  }

  // Send one teacher request for question `qid` and draw its answer into `key` when it comes back.
  // A second click while one is out is ignored, so no reply is ever dropped.
  async function ask(qid, key, body, onReply = null) {
    save();
    if (talk[qid]?.[key]?.pending) return;
    talk[qid] = { ...talk[qid], [key]: { pending: true } };
    draw();
    const reply = await post({ question_id: qid, ...body });
    const extra = !reply?.error && onReply ? onReply(reply) : {};
    talk[qid] = { ...talk[qid], ...extra, [key]: reply };
    draw();
  }

  root.addEventListener("click", (event) => {
    const target = event.target?.closest?.("[data-action]");
    if (!target) return;
    const action = target.getAttribute("data-action");
    const value = (name) => target.getAttribute(name);
    if (action === "explain") {
      const qid = value("data-question");
      const cur = talk[qid] || {};
      const turn = cur.turn ?? 0;
      const style = ANGLES[turn % ANGLES.length];
      const avoid = strings(cur.seen);
      ask(qid, "lesson", { action: "explain", style, ...(avoid.length ? { avoid } : {}) }, (reply) => ({
        turn: turn + 1,
        seen: [...new Set([...avoid, reply.lesson, ...(reply.source === "model" ? [reply.analogy] : [])].filter((s) => typeof s === "string" && s.trim()))].slice(-12),
      }));
      return;
    }
    if (action === "pair") {
      // The pair's lesson is built from parsed facts by the teacher endpoint; a failed one is asked again.
      const other = field("pair_with");
      if (!other || !state.component) return;
      state = { ...state, pair: other };
      const pid = lessonId(state);
      if (talk[pid]?.pair && !talk[pid].pair.error) draw();
      else ask(pid, "pair", { action: "pair" });
      return;
    }
    if (action === "teach-back") {
      const text = (field("teach_back") || "").trim();
      if (!text) {
        const qid = value("data-question");
        save();
        talk[qid] = { ...talk[qid], check: { error: "write your explanation first" } };
        draw();
        return;
      }
      ask(value("data-question"), "check", { action: "teach_back", student_text: text });
      return;
    }
    if (action === "set-mode") {
      const mode = value("data-mode") === "pro" ? "pro" : "vibe";
      modes.set(mode);
      state = { ...state, mode };
    } else if (action === "select-question") {
      state = { ...state, question: value("data-question") };
      lit = litBoxes(teach, state);
      draw();
      root.scrollIntoView?.({ block: "start" });
      return;
    } else if (action === "select-section") {
      state = { ...initialState(data, value("data-section")), mode: state.mode };
    } else if (action === "select-tab") {
      state = { ...state, tab: value("data-tab"), component: null, shared: null, pair: null, file: null, question: null };
    } else if (action === "open-component") {
      state = { ...state, component: value("data-component"), shared: null, pair: null, file: null, question: null };
    } else if (action === "open-changed") {
      // A part the merge changed, from the list at the top: its own language, then its lesson.
      const name = value("data-name");
      const opened = value("data-kind") === "shared" ? { shared: name } : { component: name };
      state = { ...initialState(data, value("data-section")), mode: state.mode, ...opened };
    } else if (action === "open-shared") {
      state = { ...state, shared: value("data-shared"), component: null, pair: null, file: null, question: null };
    } else if (action === "open-file") {
      state = { ...state, file: value("data-file"), pair: null, question: null };
    } else if (action === "back") {
      // One level up: question -> where you were; file -> component -> group -> the groups.
      if (state.question) state = { ...state, question: null };
      else if (state.file) state = { ...state, file: null };
      else if (state.pair) state = { ...state, pair: null };
      else if (state.component || state.shared) state = { ...state, component: null, shared: null };
      else state = { ...state, tab: null };
    } else {
      return;
    }
    draw();
  });

  draw();
}

// The questions packet, undefined when this server has none (404), or {error} when loading it failed.
async function loadTeach() {
  try {
    const response = await fetch("/teach.json", { cache: "no-store" });
    if (response.status === 404) return undefined;
    if (!response.ok) return { error: `Server returned HTTP ${response.status}` };
    return await response.json();
  } catch (err) {
    return { error: String(err?.message || err) };
  }
}

/** What the merge in the address (`?from=SHA&to=SHA`, as the post-merge hook opens it) changed:
 * undefined without both, or {error} when the server could not say (#9326). */
export async function loadChanges(search, fetchFn = fetch) {
  const query = new URLSearchParams(search || "");
  const from = query.get("from");
  const to = query.get("to");
  if (!from || !to) return undefined;
  try {
    const response = await fetchFn(`/changes.json?${new URLSearchParams({ from, to })}`, { cache: "no-store" });
    const said = await response.json().catch(() => null);
    if (!response.ok) return { error: typeof said?.error === "string" && said.error ? said.error : `Server returned HTTP ${response.status}` };
    return said && typeof said === "object" ? said : { error: "the server sent no answer" };
  } catch (err) {
    return { error: String(err?.message || err) };
  }
}

/** Fetch `/overview.json` from the local server and mount the overview app into `root`. */
export async function boot(root) {
  try {
    const response = await fetch("/overview.json", { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`Server returned HTTP ${response.status}`);
    }
    const data = await response.json();
    if (data?.project && typeof document !== "undefined") {
      document.title = `Meet Your Code — ${data.project}`;
    }
    createApp(root, data, await loadTeach(), postTeacher, modeStore, await loadChanges(globalThis.location?.search));
  } catch (err) {
    root.innerHTML = `<div class="ov-error">Could not load project overview: ${esc(err?.message || err)}</div>`;
  }
}

if (typeof document !== "undefined" && typeof fetch === "function") {
  const root = document.getElementById("app");
  if (root) boot(root);
}
