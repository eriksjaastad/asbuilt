// The overview page's modules as functions, then once in a real browser against `meet-your-code DIR`.
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { chromium } from "playwright-core";
import {
  ANGLES,
  CHANGES_TITLE,
  MARKS_NOTE,
  NO_PATH_HINT,
  NO_PATH_LABEL,
  PACKAGES_TITLE,
  CARDS_SHOWN,
  QUESTIONS_TITLE,
  createApp,
  modeStore,
  postTeacher,
  renderCheck,
  renderFunctionCard,
  renderLesson,
  renderQuestionVisual,
  esc,
  initialState,
  lessonId,
  loadChanges,
  renderChanges,
  renderComponentLesson,
  renderPairLesson,
  renderHeader,
  renderOverview,
  renderPackages,
  safeUrl,
} from "../src/meet_your_code/page/overview.js";

function samplePythonData() {
  return {
    project: "demo-py",
    skipped: ["tests", "build"],
    packages: [
      {
        name: "click",
        spec: ">=8.1",
        registry: "pypi",
        url: "https://pypi.org/project/click/",
        dev: false,
      },
      {
        name: "pytest",
        spec: ">=8.0",
        registry: "pypi",
        url: "https://pypi.org/project/pytest/",
        dev: true,
      },
    ],
    components: {
      groups: [
        { kind: "commands", components: ["demo"] },
        { kind: "scripts", components: ["worker"] },
      ],
      components: [
        {
          name: "demo",
          kind: "commands",
          ways_in: ["console script demo = cli:run"],
          roots: ["cli.py:run:3"],
          members: [
            { id: "cli.py:run:3", name: "run()", why: "entry point" },
          ],
        },
        {
          name: "worker",
          kind: "scripts",
          ways_in: ["python worker.py"],
          roots: ["worker.py:main:3"],
          members: [
            { id: "worker.py:main:3", name: "main()", why: "entry point" },
          ],
        },
      ],
      shared: [
        {
          name: "util.py",
          file: "sub/util.py",
          used_by: ["demo", "worker"],
          members: [
            {
              id: "sub/util.py:shared_helper:1",
              name: "shared_helper()",
              used_by: {
                demo: "reached from run()",
                worker: "reached from main()",
              },
            },
          ],
        },
      ],
      no_path_found: [
        { id: "sub/util.py:orphan_fn:5", name: "orphan_fn()" },
      ],
      arrows: [],
      entries_reaching_nothing: [],
      not_proven: [],
      files_not_read: [],
    },
    files: [
      { id: "cli.py", name: "cli.py", boxes: ["cli.py:run:3"], calls: [] },
      { id: "worker.py", name: "worker.py", boxes: ["worker.py:main:3"], calls: [] },
      {
        id: "sub/util.py",
        name: "util.py",
        boxes: ["sub/util.py:shared_helper:1", "sub/util.py:orphan_fn:5"],
        calls: [],
      },
    ],
    boxes: {
      "cli.py:run:3": {
        id: "cli.py:run:3",
        file: "cli.py",
        name: "run()",
        lines: [3, 8],
        plain: ["Reads the API token and delegates to shared_helper."],
        proven: "Calls shared_helper() and returns its result.",
        badges: ["env", "calls out"],
        security: [
          {
            fact: { kind: "env", how: "read", name: "API_TOKEN" },
            plain: "This reads API_TOKEN from the environment.",
            expert: "os.environ.get('API_TOKEN') reads API_TOKEN.",
          },
        ],
        text: "def run():\n    return shared_helper()\n",
        rest: null,
        calls: ["sub/util.py:shared_helper:1"],
      },
      "worker.py:main:3": {
        id: "worker.py:main:3",
        file: "worker.py",
        name: "main()",
        lines: [3, 6],
        plain: ["Runs the background job."],
        proven: null,
        badges: [],
        security: [],
        text: "def main():\n    return shared_helper()\n",
        rest: null,
        calls: ["sub/util.py:shared_helper:1"],
      },
      "sub/util.py:shared_helper:1": {
        id: "sub/util.py:shared_helper:1",
        file: "sub/util.py",
        name: "shared_helper()",
        lines: [1, 3],
        plain: ["Returns a constant value."],
        proven: null,
        badges: [],
        security: [],
        text: "def shared_helper():\n    return 1\n",
        rest: null,
        calls: [],
      },
      "sub/util.py:orphan_fn:5": {
        id: "sub/util.py:orphan_fn:5",
        file: "sub/util.py",
        name: "orphan_fn()",
        lines: [5, 7],
        plain: ["Standalone utility."],
        proven: null,
        badges: [],
        security: [],
        text: "def orphan_fn():\n    return 2\n",
        rest: null,
        calls: [],
      },
    },
  };
}

function sampleJsData() {
  return {
    project: "@acme/web-app",
    skipped: [],
    not_read: [],
    packages: [],
    components: null,
    js_components: {
      groups: [{ kind: "web pages", components: ["App"] }],
      components: [
        {
          name: "App",
          kind: "web pages",
          ways_in: ["createRoot render in src/app.tsx"],
          roots: ["src/app.tsx:greet:3"],
          members: [
            { id: "src/app.tsx:greet:3", name: "greet()", file: "src/app.tsx", why: "entry point" },
            { id: "src/util.ts:formatName:1", name: "formatName()", file: "src/util.ts", why: "reached from greet()" },
          ],
        },
      ],
      shared: [],
      no_path_found: [],
    },
    files: [
      { id: "src/app.tsx", boxes: ["src/app.tsx:greet:3"], imports: ["src/util.ts"] },
      { id: "src/util.ts", boxes: ["src/util.ts:formatName:1"], imports: [] },
    ],
    boxes: {
      "src/app.tsx:greet:3": {
        id: "src/app.tsx:greet:3", file: "src/app.tsx", name: "greet()", lines: [3, 5], plain: [], proven: null,
        badges: [], security: [], text: "export function greet(who) {}\n", rest: null, calls: ["src/util.ts:formatName:1"],
      },
      "src/util.ts:formatName:1": {
        id: "src/util.ts:formatName:1", file: "src/util.ts", name: "formatName()", lines: [1, 3], plain: [], proven: null,
        badges: [], security: [], text: "export function formatName(n) {}\n", rest: null, calls: [],
      },
    },
  };
}

// A root that records the click handler createApp installs, and a click on an element with these attributes.
function fakeRoot() {
  const listeners = new Map();
  const root = { innerHTML: "", addEventListener: (type, fn) => listeners.set(type, fn) };
  const click = (attrs) =>
    listeners.get("click")({ target: { closest: () => ({ getAttribute: (k) => attrs[k] ?? null }) } });
  const change = (name, value) =>
    listeners.get("change")?.({ target: { value, getAttribute: (k) => (k === "name" ? name : null) } });
  return { root, click, change };
}

function sampleTeach() {
  return {
    questions: [
      {
        id: "secrets",
        question: "Where do the secrets and configuration settings live?",
        concept: "Environment variables live on the computer, not in the code.",
        vibe_summary: "Your code touches the environment in 1 place, referencing API_KEY.",
        box_ids: ["cli.py:run:3", "gone.py:missing:1"],
      },
      { id: "libraries", question: "Which <libraries>?", concept: "c", vibe_summary: "v", box_ids: [] },
    ],
  };
}

test("a question opens its answer and lights its boxes, which stay lit while walking the components", () => {
  const data = samplePythonData();
  const { root, click } = fakeRoot();
  createApp(root, data, sampleTeach());
  assert.ok(root.innerHTML.includes(esc(QUESTIONS_TITLE)));
  assert.ok(root.innerHTML.includes("Which &lt;libraries&gt;?"));
  assert.equal(root.innerHTML.includes("<libraries>"), false);

  click({ "data-action": "select-question", "data-question": "secrets" });
  let html = root.innerHTML;
  assert.ok(html.includes("referencing API_KEY"));
  assert.ok(html.includes("Environment variables live on the computer"));
  assert.ok(html.includes('class="ov-fn-card ov-lit" data-box-id="cli.py:run:3"'));
  assert.equal(html.includes("gone.py"), false, "a box the overview does not have is never drawn");
  assert.ok(html.includes('data-question="secrets" aria-pressed="true"'));

  click({ "data-action": "back" });
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  click({ "data-action": "open-component", "data-component": "demo" });
  click({ "data-action": "open-file", "data-file": "cli.py" });
  assert.ok(root.innerHTML.includes('class="ov-fn-card ov-lit" data-box-id="cli.py:run:3"'));

  click({ "data-action": "select-question", "data-question": "libraries" });
  html = root.innerHTML;
  assert.ok(html.includes("No function or class Meet Your Code read is part of this answer."));
  assert.equal(html.includes("ov-lit"), false);
});

// A root whose form fields read from `fields`, so a click can send what the user typed.
function formRoot(fields) {
  const made = fakeRoot();
  made.root.querySelector = (sel) => {
    const name = sel.match(/name="([^"]+)"/)?.[1];
    return name in fields ? { value: fields[name] } : null;
  };
  return made;
}

test("explain cycles five angles with one button and teach-back sends the user's words", async () => {
  const data = samplePythonData();
  const fields = { teach_back: "  run() reads API_KEY  " };
  const { root, click } = formRoot(fields);
  const sent = [];
  let press = 0;
  createApp(root, data, sampleTeach(), async (body) => {
    sent.push(body);
    if (body.action === "teach_back") {
      return { source: "curriculum", verdict: "not_checked", what_the_code_does: "It reads API_KEY.",
               right: [], named: [{ text: "run() reads API_KEY from the environment", where: "lines 3-5 of run.py" }],
               wrong: [], missed: [] };
    }
    press += 1;
    const fromModel = press >= 4;
    return { source: fromModel ? "model" : "curriculum", style: body.style, angle: `Angle <${press}>`,
             lesson: `Lesson ${press} (${body.style}) <b>`, analogy: fromModel ? `Fresh analogy ${press}` : "Static cabinet.", check_question: "Where?" };
  });
  click({ "data-action": "select-question", "data-question": "secrets" });
  assert.equal(root.innerHTML.includes('<select name="style">'), false, "dropdown is replaced by one button");
  assert.ok(root.innerHTML.includes(">Explain it a different way</button>"));

  const shownLessons = [];
  for (let i = 0; i < 5; i += 1) {
    click({ "data-action": "explain", "data-question": "secrets" });
    if (i === 0) assert.ok(root.innerHTML.includes("Working on it"));
    await new Promise((r) => setTimeout(r, 0));
    // Self-check #5: the page must read and show the Python `angle` field on every press.
    assert.ok(root.innerHTML.includes(`Angle &lt;${i + 1}&gt;`), `missing angle on press ${i + 1}`);
    assert.ok(root.innerHTML.includes(`Lesson ${i + 1} (${ANGLES[i]}) &lt;b&gt;`));
    if (i === 1 || i === 2) assert.equal(root.innerHTML.includes("Static cabinet."), false, "offline angles do not repeat static analogy");
    if (i >= 3) assert.ok(root.innerHTML.includes(`Fresh analogy ${i + 1}`), "model replies show their fresh analogy");
    shownLessons.push(root.innerHTML.match(/Lesson \d+ \([^)]+\)/)[0]);
  }
  assert.equal(new Set(shownLessons).size, 5, "five presses show five different explanations");
  assert.deepEqual(sent.map((b) => b.style), ["analogy", "visual", "pseudocode", "story", "example"]);
  assert.equal(sent[0].avoid, undefined);
  assert.deepEqual(sent[1].avoid, ["Lesson 1 (analogy) <b>"]);
  assert.ok(sent[4].avoid.includes("Fresh analogy 4"));

  click({ "data-action": "teach-back", "data-question": "secrets" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "secrets", action: "teach_back", student_text: "run() reads API_KEY" });
  assert.ok(root.innerHTML.includes("can't tell whether your explanation is right"));
  assert.ok(root.innerHTML.includes("run() reads API_KEY"), "the typed words stay in the box");

  fields.teach_back = "   ";
  click({ "data-action": "teach-back", "data-question": "secrets" });
  assert.equal(sent.length, 6, "nothing is sent for an empty explanation");
  assert.ok(root.innerHTML.includes("write your explanation first"));
});

test("offline teach-back never shows a verdict; a model's verdict names who judged it", () => {
  const at = (text, where) => ({ text, where });
  // Even a result that (wrongly) carries `right` or `wrong` items offline never shows them as judged.
  const offline = renderCheck({ verdict: "not_checked", what_the_code_does: "x", right: [at("R", "line 1 of r.py")],
                                named: [at("F", "line 2 of f.py")], wrong: [at("W", "line 3 of w.py")],
                                missed: [at("G", "line 4 of g.py")], not_found: [at("You wrote X_KEY, but …", "")] });
  assert.match(offline, /can't tell whether your explanation is right/);
  assert.doesNotMatch(offline, /got these right|got these wrong|judged|correct|Spot on|>R<|>W</i);
  assert.ok(offline.includes("You named these. Check you said what the code does:") && offline.includes("You missed these:"));
  assert.ok(offline.includes("Not found in your code:") && offline.includes("You wrote X_KEY"));
  for (const where of ["line 2 of f.py", "line 4 of g.py"]) {
    assert.ok(offline.includes(`<span class="ov-where">${where}</span>`), where);
  }
  // Every fact is checked; a long list shows the first eight and counts the rest.
  const long = renderCheck({ verdict: "not_checked", what_the_code_does: "x",
                             missed: Array.from({ length: 11 }, (_, n) => at(`fact ${n}`, `line ${n + 1} of a.py`)) });
  assert.ok(long.includes("fact 7") && !long.includes("fact 8") && long.includes("…and 3 more"));
  // An unknown verdict is treated as unchecked, never as a pass.
  assert.match(renderCheck({ verdict: "perfect", what_the_code_does: "x" }), /can't tell/);
  const model = renderCheck({ source: "model", verdict: "needs_review", right: [at("reads A", "line 1 of a.py")],
                              wrong: [at("reads <K>", "lines 6-7 of <k>.py")], missed: [at("reads M", "")],
                              coach_reply: "Close.", what_the_code_does: "x" });
  assert.ok(model.includes("Your AI model judged something wrong or missing."));
  assert.ok(model.includes("its wording was not checked."));
  assert.ok(model.includes("You got these right:") && model.includes("You got these wrong:") && model.includes("You missed these:"));
  assert.ok(model.includes("reads &lt;K&gt; <span class=\"ov-where\">lines 6-7 of &lt;k&gt;.py</span>"));
  assert.ok(model.includes("<li>reads M</li>"), "an item with no parsed place shows no empty location");
  assert.match(renderCheck({ error: "<boom>" }), /Could not check this: &lt;boom&gt;/);
});

test("overlapping teacher requests never leave an answer stuck, and a double click sends once", async () => {
  const data = samplePythonData();
  const { root, click } = formRoot({ style: "analogy", teach_back: "it reads API_KEY" });
  const waiting = [];
  createApp(root, data, sampleTeach(), (body) => new Promise((resolve) => waiting.push({ body, resolve })));
  click({ "data-action": "select-question", "data-question": "secrets" });
  click({ "data-action": "explain", "data-question": "secrets" });
  click({ "data-action": "explain", "data-question": "secrets" });
  click({ "data-action": "teach-back", "data-question": "secrets" });
  assert.deepEqual(waiting.map((w) => w.body.action), ["explain", "teach_back"], "the second Explain is not sent");
  // Replies in the opposite order to the requests.
  waiting[1].resolve({ source: "curriculum", verdict: "not_checked", what_the_code_does: "It reads API_KEY." });
  await new Promise((r) => setTimeout(r, 0));
  waiting[0].resolve({ source: "curriculum", lesson: "The lesson." });
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(root.innerHTML.includes("The lesson."));
  assert.ok(root.innerHTML.includes("can't tell whether your explanation is right"));
  assert.equal(root.innerHTML.includes("Working on it"), false);
  assert.equal(root.innerHTML.includes("Checking…"), false);
});

test("what the user typed and explained survives leaving the question and coming back", async () => {
  const data = samplePythonData();
  const fields = { teach_back: "my <own> words" };
  const { root, click } = formRoot(fields);
  const sent = [];
  createApp(
    root,
    data,
    sampleTeach(),
    async (body) => (sent.push(body.style), { source: "curriculum", angle: "Everyday comparison", lesson: `Got ${body.style}` }),
    { get: () => "vibe", set() {} }
  );
  click({ "data-action": "select-question", "data-question": "secrets" });
  click({ "data-action": "explain", "data-question": "secrets" });
  await new Promise((r) => setTimeout(r, 0));
  click({ "data-action": "select-question", "data-question": "libraries" }); // leaving saves secrets' form & turn
  fields.teach_back = "";
  click({ "data-action": "select-question", "data-question": "secrets" });
  assert.ok(root.innerHTML.includes("Got analogy"));
  assert.ok(root.innerHTML.includes("my &lt;own&gt; words</textarea>"));
  click({ "data-action": "explain", "data-question": "secrets" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent, ["analogy", "visual"]);
});

// #9295: the lessons teach.py writes for the sample's components and shared file.
function lessonTeach() {
  const lesson = (id, name, walk) => ({
    id, kind: id.split(":")[0], name, question: `What is ${name} for?`, concept: "c",
    vibe_summary: `${name} is a command. It does <things>.`, pro_summary: `pro ${name}`, check_question: "q?",
    walk: walk.map((text) => ({ text })), box_ids: [],
  });
  return {
    questions: sampleTeach().questions,
    lessons: [
      lesson("component:python:demo", "demo", ["It starts at run(), an entry function of demo.", "run() calls <shared_helper>()."]),
      lesson("shared:python:sub/util.py", "sub/util.py", []),
      lesson("component:javascript:App", "App", ["It starts at greet()."]),
    ],
  };
}

test("clicking a component opens its own lesson: what it is for, the walk, the button and the practice box", async () => {
  const data = samplePythonData();
  const fields = { teach_back: "run calls the <helper>" };
  const { root, click } = formRoot(fields);
  const sent = [];
  createApp(root, data, lessonTeach(), async (body) => (sent.push(body), { source: "curriculum", lesson: `Told ${body.style}` }),
            { get: () => "vibe", set() {} });
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  click({ "data-action": "open-component", "data-component": "demo" });
  let html = root.innerHTML;
  assert.ok(html.includes("“What is demo for?”"));
  assert.ok(html.includes("It does &lt;things&gt;."), "the answer is escaped");
  assert.ok(html.includes("<li>run() calls &lt;shared_helper&gt;().</li>"), "the walk, one step per item, escaped");
  assert.ok(html.includes('data-action="explain" data-question="component:python:demo">Explain it a different way</button>'));
  assert.ok(html.includes('data-action="teach-back" data-question="component:python:demo"'));
  assert.ok(html.includes('data-action="open-file" data-file="cli.py"'), "the files are still there to open");

  click({ "data-action": "explain", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "component:python:demo", action: "explain", style: "analogy" });
  assert.ok(root.innerHTML.includes("Told analogy"));

  // Opening a file leaves the lesson; coming back finds the typed words and the lesson as they were.
  click({ "data-action": "open-file", "data-file": "cli.py" });
  assert.equal(root.innerHTML.includes("What is demo for?"), false, "a file view shows its functions, not the lesson");
  fields.teach_back = "";
  click({ "data-action": "back" });
  html = root.innerHTML;
  assert.ok(html.includes("run calls the &lt;helper&gt;</textarea>"));
  assert.ok(html.includes("Told analogy"));

  // A shared helper file has its own lesson, and says so when no walk reaches it.
  click({ "data-action": "back" });
  click({ "data-action": "select-tab", "data-tab": "shared" });
  click({ "data-action": "open-shared", "data-shared": "sub/util.py" });
  html = root.innerHTML;
  assert.ok(html.includes("“What is sub/util.py for?”"));
  assert.ok(html.includes("no step-by-step walk into this part"));
  assert.ok(html.includes('data-question="shared:python:sub/util.py"'));

  // With no lessons in the packet (an older server), a component opens as before.
  const bare = renderOverview(data, { ...initialState(data), tab: "group:commands", component: "demo" }, sampleTeach());
  assert.equal(bare.includes("ov-component-lesson"), false);
});

// #9326: what /changes.json says a merge changed in the sample project.
function sampleChanges() {
  return {
    drawn: "match",
    commits: ["Merge pull request #9", "feat: Make <demo> faster (#1)"],
    commit_count: 2,
    parts: [
      { kind: "component", language: "python", name: "demo", files: ["cli.py"] },
      { kind: "shared", language: "python", name: "sub/util.py", files: ["sub/util.py"] },
    ],
    outside: ["README.md"],
    deleted: ["old <thing>.py"],
  };
}

test("a merge's page opens on what it changed; the changed parts are marked and lead to their lessons", async () => {
  const data = samplePythonData();
  const { root, click } = formRoot({});
  const sent = [];
  createApp(root, data, lessonTeach(), async (body) => (sent.push(body), { source: "curriculum", lesson: "Told" }),
            { get: () => "vibe", set() {} }, sampleChanges());
  let html = root.innerHTML;
  assert.ok(html.includes(CHANGES_TITLE));
  assert.ok(html.indexOf(CHANGES_TITLE) < html.indexOf("Explore the parts of your app"), "the merge comes first");
  assert.ok(html.indexOf(CHANGES_TITLE) < html.indexOf("ov-questions"), "before the questions too, which lead on a phone");
  assert.match(html, /data-name="sub\/util.py">\s*<div class="ov-card-head"><span class="ov-card-title mono">util.py<\/span>/, "short name, no language");
  assert.ok(html.includes("<li>feat: Make &lt;demo&gt; faster (#1)</li>"), "commit subjects, escaped");
  assert.ok(html.includes(`<p class="ov-card-meta">${MARKS_NOTE}</p>`), "the marks' known limit, said once under the heading");
  assert.ok(html.includes('data-action="open-changed" data-section="py" data-kind="component" data-name="demo"'));
  assert.ok(html.includes('data-action="open-changed" data-section="py" data-kind="shared" data-name="sub/util.py"'));
  assert.ok(html.includes('<li class="mono">README.md</li>'), "a changed file in no part, by name");
  assert.ok(html.includes('<li class="mono">old &lt;thing&gt;.py</li>'), "a deleted file, escaped");
  // The group cards say how many of their parts changed; a group with none says nothing.
  assert.match(html, /ov-card ov-changed" data-action="select-tab" data-tab="group:commands">[\s\S]*?1 changed/);
  assert.match(html, /class="ov-card" data-action="select-tab" data-tab="group:scripts"/);
  assert.match(html, /ov-card ov-changed" data-action="select-tab" data-tab="shared"/);

  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  assert.ok(root.innerHTML.includes('class="ov-card ov-changed" data-action="open-component" data-component="demo"'));
  click({ "data-action": "select-tab", "data-tab": "group:scripts" });
  assert.ok(root.innerHTML.includes('class="ov-card" data-action="open-component" data-component="worker"'), "unchanged is unmarked");
  assert.equal(root.innerHTML.includes("ov-changed-badge"), false);
  click({ "data-action": "back" });

  // From the list, a changed part opens its own lesson, with the explain button and Practice your answer.
  click({ "data-action": "open-changed", "data-section": "py", "data-kind": "component", "data-name": "demo" });
  html = root.innerHTML;
  assert.ok(html.includes("“What is demo for?”"));
  assert.ok(html.includes('data-action="explain" data-question="component:python:demo"'));
  assert.ok(html.includes('data-action="teach-back" data-question="component:python:demo"'));
  assert.equal(html.includes(CHANGES_TITLE), false, "the lesson stands alone");
  click({ "data-action": "explain", "data-question": "component:python:demo" });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(sent.at(-1).question_id, "component:python:demo");
  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes(CHANGES_TITLE), "Back returns to the merge");
  click({ "data-action": "open-changed", "data-section": "py", "data-kind": "shared", "data-name": "sub/util.py" });
  assert.ok(root.innerHTML.includes("“What is sub/util.py for?”"));
});

test("without a merge the page is as before, and a merge the server could not read says why", () => {
  const data = samplePythonData();
  const plain = renderOverview(data, initialState(data), lessonTeach());
  assert.equal(plain, renderOverview(data, initialState(data), lessonTeach(), new Set(), {}, undefined));
  assert.equal(plain.includes(CHANGES_TITLE), false);
  assert.equal(plain.includes("ov-changed"), false);
  assert.equal(renderChanges(undefined), "");
  const failed = renderChanges({ error: "git diff failed: <bad>" });
  assert.ok(failed.includes("Could not read what this merge changed: git diff failed: &lt;bad&gt;"));
  const empty = renderChanges({ drawn: "match", commits: [], parts: [], outside: [], deleted: [] });
  assert.ok(empty.includes("It changed no charted part of your program."));
  assert.equal(empty.includes(MARKS_NOTE), false, "no marks, no note about them");
  for (const [drawn, why] of [["other_commit", "a different commit"], ["uncommitted", "uncommitted changes"]]) {
    const unplaced = renderChanges({ drawn, commits: ["c"], parts: [], outside: ["a.py"], deleted: [] });
    assert.ok(unplaced.includes(why), drawn);
    assert.equal(unplaced.includes("It changed no charted part"), false, "never claims no part changed when it could not tell");
    assert.ok(unplaced.includes('<h3 class="ov-changes-sub">Changed files</h3>'));
    assert.equal(unplaced.includes(MARKS_NOTE), false);
  }
  const long = renderChanges({ ...sampleChanges(), commits: ["one"], commit_count: 51 });
  assert.ok(long.includes("<li>+50 more</li>"));
});

test("changed parts come first in their lists, and a JavaScript one opens under its own language", () => {
  const data = { ...samplePythonData(), js_components: sampleJsData().js_components };
  Object.assign(data.boxes, sampleJsData().boxes);
  // A second command and a second shared file, listed after the first ones; only the later ones changed.
  data.components.components.push({ name: "zeta", kind: "commands", ways_in: [], roots: [], members: [] });
  data.components.groups[0].components.push("zeta");
  data.components.shared.push({ name: "b.py", file: "sub/b.py", used_by: ["demo", "worker"], members: [] });
  const changes = {
    drawn: "match", commits: [], outside: [], deleted: [],
    parts: [
      { kind: "component", language: "python", name: "zeta", files: ["zeta.py"] },
      { kind: "shared", language: "python", name: "sub/b.py", files: ["sub/b.py"] },
      { kind: "component", language: "javascript", name: "App", files: ["src/App.jsx"] },
    ],
  };
  const { root, click } = fakeRoot();
  createApp(root, data, lessonTeach(), async () => ({}), { get: () => "vibe", set() {} }, changes);
  const top = root.innerHTML.slice(root.innerHTML.indexOf(CHANGES_TITLE), root.innerHTML.indexOf("ov-layout"));
  const listed = [...top.matchAll(/data-action="open-changed" data-section="([a-z]+)" data-kind="[a-z]+" data-name="([^"]+)"/g)].map((m) => `${m[1]}:${m[2]}`);
  assert.deepEqual(listed, ["py:zeta", "py:sub/b.py", "js:App"], "every changed part, each under its own language");
  assert.ok(top.includes("zeta (Python)") && top.includes("App (JavaScript / TypeScript)"), "both languages changed, so each is named");
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  let html = root.innerHTML;
  assert.ok(html.indexOf('data-component="zeta"') < html.indexOf('data-component="demo"'), "the changed command moves first");
  assert.ok(html.includes('class="ov-card ov-changed" data-action="open-component" data-component="zeta"'));
  assert.ok(html.includes('class="ov-card" data-action="open-component" data-component="demo"'));
  click({ "data-action": "select-tab", "data-tab": "shared" });
  html = root.innerHTML;
  assert.ok(html.indexOf('data-shared="sub/b.py"') < html.indexOf('data-shared="sub/util.py"'), "the changed shared file moves first");
  assert.ok(html.includes('class="ov-card" data-action="open-shared" data-shared="sub/util.py"'));
  click({ "data-action": "back" });
  click({ "data-action": "open-changed", "data-section": "js", "data-kind": "component", "data-name": "App" });
  html = root.innerHTML;
  assert.ok(html.includes("“What is App for?”"), "the JavaScript lesson, not a Python one");
  assert.ok(html.includes('data-question="component:javascript:App"'));
  click({ "data-action": "back" });
  click({ "data-action": "select-section", "data-section": "js" });
  assert.match(root.innerHTML, /ov-card ov-changed" data-action="select-tab" data-tab="group:web pages">[\s\S]*?1 changed/);
});

test("loadChanges asks only when the address carries both ends of the merge", async () => {
  const asked = [];
  const answer = (status, body) => async (url) => (asked.push(url), { ok: status === 200, status, json: async () => body });
  assert.equal(await loadChanges("", answer(200, {})), undefined);
  assert.equal(await loadChanges(`?from=${"a".repeat(40)}`, answer(200, {})), undefined);
  assert.deepEqual(asked, []);
  const got = await loadChanges(`?from=${"a".repeat(40)}&to=${"b".repeat(40)}`, answer(200, { parts: [] }));
  assert.deepEqual(got, { parts: [] });
  assert.equal(asked[0], `/changes.json?from=${"a".repeat(40)}&to=${"b".repeat(40)}`);
  assert.deepEqual(await loadChanges("?from=x&to=y", answer(400, { error: "not a full commit id: 'x'" })), { error: "not a full commit id: 'x'" });
  assert.deepEqual(await loadChanges("?from=x&to=y", answer(404, null)), { error: "Server returned HTTP 404" });
  assert.deepEqual(await loadChanges("?from=x&to=y", async () => { throw new Error("offline"); }), { error: "offline" });
});

test("a JavaScript component's lesson is found under its own language", () => {
  const data = sampleJsData();
  const html = renderOverview(data, { ...initialState(data), tab: "group:web pages", component: "App" }, lessonTeach());
  assert.ok(html.includes("“What is App for?”"));
  assert.equal(lessonId({ section: "js", component: "App" }), "component:javascript:App");
  assert.equal(lessonId({ section: "py", component: "demo", file: "cli.py" }), null);
  assert.equal(lessonId({ section: "py", shared: "sub/util.py" }), "shared:python:sub/util.py");
  assert.equal(renderComponentLesson(undefined), "");
});

// #9296: a component's lesson offers the other components; picking one asks the teacher endpoint for the
// pair's parsed lesson and shows where they meet, each one's path there, and the two teacher boxes.
test("picking a second component shows the path between them, or says plainly none was found", async () => {
  const data = samplePythonData();
  const teach = lessonTeach();
  teach.lessons.push({ ...teach.lessons[0], id: "component:python:worker", name: "worker" });
  teach.lessons = teach.lessons.map((x) => ({ ...x, language: x.id.split(":")[1] })); // as teach.py writes them
  const fields = { teach_back: "", pair_with: "python:worker" };
  const { root, click } = formRoot(fields);
  const sent = [];
  const pair = {
    id: "pair:python:demo|python:worker", kind: "pair", parts: ["demo", "worker"], meet: "sub/util.py",
    question: "How do demo and worker work together?", vibe_summary: "They meet in <sub/util.py>.", pro_summary: "pro pair",
    check_question: "where?", box_ids: ["cli.py:run:3", "gone.py:x:1"],
    sides: [
      { part: "demo", walk: [{ text: "It starts at run()." }, { text: "run() calls helper()." }] },
      { part: "worker", walk: [] },
    ],
  };
  const replies = { pair, explain: { source: "curriculum", lesson: "Told pair" } };
  createApp(root, data, teach, async (body) => (sent.push(body), replies[body.action]), { get: () => "vibe", set() {} });
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  click({ "data-action": "open-component", "data-component": "demo" });
  let html = root.innerHTML;
  assert.ok(html.includes('<option value="python:worker">worker</option>'), "the other component of the same language is offered");
  assert.equal(html.includes('<option value="python:demo">'), false, "a component is not paired with itself");
  assert.ok(html.includes('<option value="javascript:App">App (JavaScript / TypeScript)</option>'), "another language's component can be picked too");

  click({ "data-action": "pair" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "pair:python:demo|python:worker", action: "pair" });
  html = root.innerHTML;
  assert.ok(html.includes("“How do demo and worker work together?”"));
  assert.ok(html.includes("They meet in &lt;sub/util.py&gt;."), "the answer is escaped");
  assert.ok(html.includes("From demo to sub/util.py"));
  assert.ok(html.includes("<li>run() calls helper().</li>"));
  assert.ok(html.includes("No step-by-step path from worker"), "a side with no walk says so");
  assert.ok(html.includes('data-action="explain" data-question="pair:python:demo|python:worker"'));
  assert.equal(html.includes("What is demo for?"), false, "the pair replaces the component's own lesson");
  assert.ok(html.includes('data-box-id="cli.py:run:3"'), "each box a claim is tied to is drawn as a card");
  assert.equal(html.includes("gone.py"), false, "a box the overview does not have is never drawn");
  assert.ok(renderPairLesson(pair, {}, "pro").includes("pro pair"), "Pro mode shows the Pro summary, crossings and all");

  click({ "data-action": "explain", "data-question": "pair:python:demo|python:worker" });
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent.at(-1), { question_id: "pair:python:demo|python:worker", action: "explain", style: "analogy" });
  assert.ok(root.innerHTML.includes("Told pair"));

  // Back returns to the component; picking the same part again reuses the answer instead of asking twice.
  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes("What is demo for?"));
  const asked = sent.length;
  click({ "data-action": "pair" });
  assert.equal(sent.length, asked);
  assert.ok(root.innerHTML.includes("Told pair"), "the pair's lesson is kept");

  // None found: the lesson says so in plain words and draws no path.
  const none = renderPairLesson({ ...pair, meet: "", sides: [], vibe_summary: "Meet Your Code found no parsed path between demo and worker." });
  assert.ok(none.includes("found no parsed path"));
  assert.equal(none.includes("ov-walk-steps"), false);
  assert.ok(renderPairLesson({ error: "unknown pair" }).includes("Could not find the path: unknown pair"));
  assert.equal(lessonId({ section: "py", component: "demo", pair: "python:worker" }), "pair:python:demo|python:worker");
});

test("postTeacher sends same-site JSON and turns every failure into a plain error", async () => {
  const real = globalThis.fetch;
  const calls = [];
  const reply = (status, body) => async (url, opts) => {
    calls.push({ url, opts });
    return { ok: status < 400, status, json: async () => (body instanceof Error ? Promise.reject(body) : body) };
  };
  try {
    globalThis.fetch = reply(200, { lesson: "ok" });
    assert.deepEqual(await postTeacher({ action: "explain" }), { lesson: "ok" });
    assert.equal(calls[0].url, "/teacher");
    assert.equal(calls[0].opts.headers["Content-Type"], "application/json");
    globalThis.fetch = reply(400, { error: "unknown question" });
    assert.deepEqual(await postTeacher({}), { error: "unknown question" });
    globalThis.fetch = reply(500, new Error("not json"));
    assert.deepEqual(await postTeacher({}), { error: "Server returned HTTP 500" });
    globalThis.fetch = reply(403, { error: { nested: true } });
    assert.deepEqual(await postTeacher({}), { error: "Server returned HTTP 403" });
    globalThis.fetch = reply(200, "a string");
    assert.deepEqual(await postTeacher({}), { error: "the server sent no answer" });
    globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
    assert.deepEqual(await postTeacher({}), { error: "Failed to fetch" });
  } finally {
    globalThis.fetch = real;
  }
});

test("a verdict shows only when the model judged it; anything else reads as unchecked", () => {
  for (const result of [
    { source: "curriculum", verdict: "solid", what_the_code_does: "x" },
    { source: "model", verdict: "constructor", what_the_code_does: "x" },
    { source: "model", verdict: "toString", what_the_code_does: "x" },
  ]) {
    const html = renderCheck(result);
    assert.match(html, /can't tell whether your explanation is right/, JSON.stringify(result));
    assert.doesNotMatch(html, /judged|function/, JSON.stringify(result));
  }
});

test("the Vibe/Pro switch changes the answer and default style, and the choice is remembered", () => {
  const data = samplePythonData();
  const teach = sampleTeach();
  teach.questions[0].pro_summary = "1 parser-proven environment touch; literal keys: <API_KEY>.";
  let saved = "vibe";
  const store = { get: () => saved, set: (m) => (saved = m) };
  const { root, click } = fakeRoot();
  createApp(root, data, teach, async () => ({}), store);
  click({ "data-action": "select-question", "data-question": "secrets" });
  let html = root.innerHTML;
  assert.ok(html.includes('data-mode="vibe" aria-pressed="true"'));
  assert.ok(html.includes("referencing API_KEY") && html.includes("The idea:"));
  assert.ok(html.includes(">Explain it a different way</button>"));
  assert.equal(html.includes("<select"), false);

  click({ "data-action": "set-mode", "data-mode": "pro" });
  html = root.innerHTML;
  assert.equal(saved, "pro");
  assert.ok(html.includes('data-mode="pro" aria-pressed="true"'));
  assert.ok(html.includes("literal keys: &lt;API_KEY&gt;."));
  assert.equal(html.includes("The idea:"), false);
  assert.ok(html.includes(">Explain it a different way</button>"));

  // A new visit opens in the remembered mode; an unknown value falls back to vibe.
  const again = fakeRoot();
  createApp(again.root, data, teach, async () => ({}), store);
  assert.ok(again.root.innerHTML.includes('data-mode="pro" aria-pressed="true"'));
  click({ "data-action": "set-mode", "data-mode": "<evil>" });
  assert.equal(saved, "vibe");
});

test("the mode is saved under the meet-your-code key", () => {
  const real = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const items = new Map();
  const fake = { getItem: (k) => (items.has(k) ? items.get(k) : null), setItem: (k, v) => items.set(k, String(v)) };
  try {
    Object.defineProperty(globalThis, "localStorage", { configurable: true, get: () => fake });
    modeStore.set("pro");
    assert.deepEqual([...items], [["meet-your-code-mode", "pro"]]);
    assert.equal(modeStore.get(), "pro");
  } finally {
    if (real) Object.defineProperty(globalThis, "localStorage", real);
    else delete globalThis.localStorage;
  }
});

test("the remembered mode survives storage that throws or is missing", () => {
  const real = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  try {
    Object.defineProperty(globalThis, "localStorage", { configurable: true, get() { throw new Error("blocked"); } });
    assert.equal(modeStore.get(), "vibe");
    modeStore.set("pro"); // does not throw
  } finally {
    if (real) Object.defineProperty(globalThis, "localStorage", real);
    else delete globalThis.localStorage;
  }
});

test("a lesson and a check never print the same words twice", () => {
  const lesson = renderLesson({ source: "curriculum", lesson: "A courier across town. More.", analogy: "A courier across town." });
  assert.equal(lesson.split("A courier across town.").length - 1, 1);
  const answer = "It reads API_KEY.";
  const check = renderCheck({ verdict: "not_checked", what_the_code_does: answer }, answer);
  assert.ok(check.includes("Compare your words with the answer above."));
  assert.equal(check.includes(answer), false);
  const pro = renderCheck({ verdict: "not_checked", what_the_code_does: answer }, "1 env touch");
  assert.ok(pro.includes(answer), "a different answer on the page still gets the code's words");
});

test("a question pointing at many functions shows the first few and says how many are marked", () => {
  const data = samplePythonData();
  const teach = sampleTeach();
  const many = Array.from({ length: CARDS_SHOWN + 3 }, (_, i) => `f.py:f${i}:${i + 1}`);
  for (const id of many) data.boxes[id] = { id, file: "f.py", name: `f${id.split(":")[1]}()`, lines: [1, 2] };
  teach.questions[0].box_ids = [...many, many[0]];
  const { root, click } = fakeRoot();
  createApp(root, data, teach, async () => ({}), { get: () => "vibe", set() {} });
  click({ "data-action": "select-question", "data-question": "secrets" });
  assert.equal(root.innerHTML.split('class="ov-fn-card ov-lit"').length - 1, CARDS_SHOWN);
  assert.ok(root.innerHTML.includes(`Showing ${CARDS_SHOWN} of ${CARDS_SHOWN + 3}. All ${CARDS_SHOWN + 3} stay marked`));
});

test("no questions packet draws no panel, and a failed one says so", () => {
  const data = samplePythonData();
  assert.equal(renderOverview(data).includes(esc(QUESTIONS_TITLE)), false);
  const failed = renderOverview(data, initialState(data), { error: "<HTTP 500>" });
  assert.ok(failed.includes("Could not load the questions: &lt;HTTP 500&gt;"));
  assert.ok(failed.includes('role="alert"'));
});

test("every question renders two chalk SVG pictures from parsed facts, proves arrows, and escapes HTML", () => {
  const twoPics = (html) =>
    html.includes('data-pic="path"') &&
    html.includes('data-pic="simple"') &&
    html.includes("Picture 1 · The path the data takes") &&
    html.includes("Picture 2 · The answer drawn simply") &&
    (html.match(/<svg viewBox="0 0 360 184"/g) || []).length === 2;

  const secretsVis = renderQuestionVisual({
    id: "secrets",
    counts: { total: 2, named_keys: 1, dynamic_keys: 1 },
    named_keys: ["<API_SECRET>"],
    box_ids: ["a.py:f:1"],
    path: { entries: ["<cli>"], keys: ["<API_SECRET>"], boxes: ["<read_key()>"], lead_key: "<API_SECRET>", lead_how: "read" },
  });
  assert.ok(twoPics(secretsVis));
  assert.ok(secretsVis.includes("M165 48 L195 48"), "ordinary env read points OS / .env -> code");
  assert.ok(secretsVis.includes("&lt;API_SECRET&gt;") && secretsVis.includes("&lt;cli&gt;") && secretsVis.includes("&lt;read_key()&gt;") && secretsVis.includes("+1 dynamic"));
  assert.equal(secretsVis.includes("<API_SECRET>") || secretsVis.includes("<cli>"), false);

  // Environment mutations (`set`, `default`, `write`, `remove`) reverse the arrow (`code -> OS / .env`); `check` draws a dashed check line.
  for (const how of ["set", "default", "write", "remove"]) {
    const mutVis = renderQuestionVisual({
      id: "secrets",
      counts: { total: 1, named_keys: 1, dynamic_keys: 0 },
      box_ids: ["a.py:f:1"],
      path: { entries: ["cli"], keys: ["FLAG"], boxes: ["set_flag()"], lead_key: "FLAG", lead_how: how },
    });
    assert.ok(mutVis.includes("M195 48 L165 48"), `${how} points code -> OS / .env`);
    assert.equal(mutVis.includes("M165 48 L195 48"), false);
  }
  const checkVis = renderQuestionVisual({
    id: "secrets",
    counts: { total: 1, named_keys: 1, dynamic_keys: 0 },
    box_ids: ["a.py:f:1"],
    path: { entries: [], keys: ["FLAG"], boxes: ["has_flag()"], lead_key: "FLAG", lead_how: "check" },
  });
  assert.ok(checkVis.includes('stroke-dasharray="4 3"') && checkVis.includes("checks FLAG"));

  const netVis = renderQuestionVisual({
    id: "network_failures",
    counts: { total: 5, caught: 3, uncaught: 2, unknown_catch: 1, no_timeout: 1 },
    path: { entries: ["<srv>"], boxes: ["<send()>"], targets: ["<api.test>"] },
  });
  assert.ok(twoPics(netVis));
  assert.ok(netVis.includes("Inside a try block") && netVis.includes("No local try block") && netVis.includes("No timeout set"));
  assert.ok(netVis.includes("&lt;srv&gt;") && netVis.includes("&lt;send()&gt;") && netVis.includes("&lt;api.test&gt;"));
  assert.ok(netVis.includes("1 call has no static try/catch proof"));

  // Unproven paths draw 0 yellow chalk arrows (`stroke="#f3df86"`), while a proven write path names its exact `beta -> save_beta()` pair.
  const unprovenFlow = renderQuestionVisual({
    id: "data_and_writes",
    counts: { entry_components: 2, input_boxes: 1, write_boxes: 3, model_boxes: 1 },
    path: { entries: ["alpha", "beta"], inputs: ["ask()"], writes: ["save()"], models: ["ai()"], input_entry: "", write_entry: "", model_entry: "" },
  });
  assert.ok(twoPics(unprovenFlow));
  assert.ok(unprovenFlow.includes("Front doors") && unprovenFlow.includes("Write-marked functions") && unprovenFlow.includes("Function that calls an AI model"));
  assert.ok(unprovenFlow.includes("ask() (unreached)") && unprovenFlow.includes("save() (unreached)") && unprovenFlow.includes("ai() (unreached)"));
  assert.equal((unprovenFlow.match(/stroke="#f3df86" stroke-width="2\.3"/g) || []).length, 0);

  const provenFlow = renderQuestionVisual({
    id: "data_and_writes",
    counts: { entry_components: 2, input_boxes: 0, write_boxes: 4, model_boxes: 0 },
    path: { entries: ["alpha", "beta"], inputs: [], writes: ["save_beta()", "u1()"], models: [], input_entry: "", write_entry: "beta", model_entry: "" },
  });
  assert.equal((provenFlow.match(/stroke="#f3df86" stroke-width="2\.3"/g) || []).length, 1);
  assert.ok(provenFlow.includes("beta → save_beta()") && provenFlow.includes("Proven call paths: beta &rarr; save_beta()."));
  assert.equal(provenFlow.includes("alpha →") || provenFlow.includes("alpha &rarr;"), false);

  const libVis = renderQuestionVisual({
    id: "libraries",
    counts: { runtime: 2, dev: 1, unreadable_manifests: 1, not_read_declarations: 2 },
    items: [{ name: "<flask>", dev: false, summary: "Web <framework>" }],
    path: { manifests: ["<pyproject.toml>"], runtime_names: ["<flask>"], dev_names: ["<ruff>"] },
  });
  assert.ok(twoPics(libVis));
  assert.ok(libVis.includes("&lt;flask&gt;") && libVis.includes("&lt;ruff&gt;") && libVis.includes("&lt;pyproject.toml&gt;") && libVis.includes("Web &lt;framework&gt;"));
  assert.ok(libVis.includes("1 unreadable manifest, 2 unread declarations"));

  const archVis = renderQuestionVisual({
    id: "architecture",
    counts: { files: 6, boxes: 12, components: 4, shared_files: 2, no_path_found: 3 },
    path: { entry_names: ["<main>"], shared_names: ["<util.py>"], unreached_names: ["<orphan()>"] },
  });
  assert.ok(twoPics(archVis));
  assert.ok(archVis.includes("Main components") && archVis.includes("Shared helper files") && archVis.includes("No proven entry path"));
  assert.ok(archVis.includes("&lt;main&gt;") && archVis.includes("&lt;util.py&gt;") && archVis.includes("&lt;orphan()&gt;"));

  // More than 8 packages: the shelf says how many it left out.
  const many = renderQuestionVisual({ id: "libraries", counts: { runtime: 10, dev: 0 }, items: Array.from({ length: 10 }, (_, i) => ({ name: `p${i}` })) });
  assert.ok(many.includes("+2 more"));

  // Multi-sentence vibe answers split into a chalkboard headline + bullet list; Vibe function cards hide Expert syntax.
  const data = samplePythonData();
  const teach = sampleTeach();
  teach.questions[0].vibe_summary = "First short sentence. Second clear fact. Third helpful point.";
  const html = renderOverview(data, { ...initialState(data), question: "secrets", mode: "vibe" }, teach, new Set(["cli.py:run:3"]));
  assert.ok(html.includes('class="ov-board"') && html.includes('class="ov-ans-lead"'));
  assert.ok(html.includes("<li>Second clear fact.</li>"));
  const box = data.boxes["cli.py:run:3"];
  assert.equal(renderFunctionCard(box, data.boxes, "", "vibe").includes("Expert:"), false);
  assert.ok(renderFunctionCard(box, data.boxes, "", "pro").includes("Expert:"));
});

test("esc escapes HTML characters and safeUrl rejects non-http(s) URLs", () => {
  assert.equal(esc('<script>alert("x")&\'</script>'), "&lt;script&gt;alert(&quot;x&quot;)&amp;&#39;&lt;/script&gt;");
  assert.equal(safeUrl("https://pypi.org/project/click/"), "https://pypi.org/project/click/");
  assert.equal(safeUrl("javascript:alert(1)"), "");
  assert.equal(safeUrl("data:text/html,<h1>x</h1>"), "");
  assert.equal(safeUrl(null), "");
});

test("dynamic text is HTML-escaped across header, notices, functions, and packages", () => {
  const data = samplePythonData();
  data.project = '<img src=x onerror="alert(1)">';
  data.skipped = ["<bad-dir>"];
  data.not_read = ["<x>.py: why"];
  data.js_error = "<js-boom>";
  data.packages_unreadable = ["<p>.json"];
  data.boxes["cli.py:run:3"].plain = ["Uses <script>bad()</script> safely."];
  data.packages.push({ name: "<b>evil</b>", spec: "<1.0", registry: "pypi", url: "javascript:alert(1)", dev: false, tags: ["<t>"] });
  const html = renderOverview(data, { ...initialState(data), component: "demo", file: "cli.py" });
  for (const raw of ["<img src=x", "<script>bad()", "<b>evil</b>", "javascript:alert(1)", "<bad-dir>", "<x>.py", "<js-boom>", "<p>.json", "<t>"]) {
    assert.equal(html.includes(raw), false, raw);
  }
  assert.ok(html.includes("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"));
  assert.ok(html.includes("Uses &lt;script&gt;bad()&lt;/script&gt; safely."));
});

test("a Python component opens to its files, and a file to that component's functions in it", () => {
  const data = samplePythonData();
  const { root, click } = fakeRoot();
  createApp(root, data);
  // The first screen is the groups, not any group's components.
  assert.ok(root.innerHTML.includes('data-action="select-tab" data-tab="group:commands"'));
  assert.ok(root.innerHTML.includes("1 component"));
  assert.equal(root.innerHTML.includes('data-action="open-component"'), false);
  assert.ok(root.innerHTML.includes("Skipped (2):"));
  click({ "data-action": "select-tab", "data-tab": "group:commands" });
  assert.ok(root.innerHTML.includes('data-action="open-component" data-component="demo"'));

  click({ "data-action": "open-component", "data-component": "demo" });
  assert.ok(root.innerHTML.includes("console script demo = cli:run"));
  assert.ok(root.innerHTML.includes('data-action="open-file" data-file="cli.py"'));
  assert.equal(root.innerHTML.includes("ov-fn-card"), false, "functions wait for a file to be opened");

  click({ "data-action": "open-file", "data-file": "cli.py" });
  const html = root.innerHTML;
  assert.ok(html.includes('data-box-id="cli.py:run:3"'));
  assert.ok(html.includes("entry point"));
  assert.ok(html.includes("Security: 1 thing to know"));
  assert.ok(html.includes("shared_helper() (sub/util.py)"));
  assert.ok(html.includes("def run():"));

  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes('data-file="cli.py"'), "back from a file is the component");
  click({ "data-action": "back" });
  assert.ok(root.innerHTML.includes('data-component="demo"'), "back from a component is its group");
  click({ "data-action": "back" });
  assert.equal(root.innerHTML.includes('data-component="demo"'), false, "back from a group is the groups");

  click({ "data-action": "select-tab", "data-tab": "group:scripts" });
  assert.ok(root.innerHTML.includes('data-component="worker"'));
});

test("no_path_found uses the honest label and soft hint and never says dead or unreached", () => {
  const data = samplePythonData();
  const html = renderOverview(data, { ...initialState(data), tab: "no_path_found" });
  assert.ok(html.includes(NO_PATH_LABEL));
  assert.ok(html.includes(NO_PATH_HINT));
  assert.ok(html.includes("orphan_fn()"));
  assert.equal(/\bdead\b|\bunreached\b/i.test(html), false);
});

test("shared helpers list and open with which components use each helper", () => {
  const data = samplePythonData();
  const state = initialState(data);
  assert.ok(renderOverview(data, { ...state, tab: "shared" }).includes("Used by: demo, worker"));
  const detail = renderOverview(data, { ...state, tab: "shared", shared: "sub/util.py" });
  assert.ok(detail.includes("demo: reached from run()"));
  assert.ok(detail.includes("worker: reached from main()"));
});

test("a JavaScript project opens on its components, with the same component, file, function path", () => {
  const data = sampleJsData();
  const { root, click } = fakeRoot();
  createApp(root, data);
  assert.ok(root.innerHTML.includes("JavaScript / TypeScript"));
  click({ "data-action": "select-tab", "data-tab": "group:web pages" });
  assert.ok(root.innerHTML.includes('data-component="App"'));
  click({ "data-action": "open-component", "data-component": "App" });
  assert.ok(root.innerHTML.includes('data-file="src/util.ts"'));
  click({ "data-action": "open-file", "data-file": "src/util.ts" });
  assert.ok(root.innerHTML.includes("reached from greet()"));
  assert.equal(root.innerHTML.includes('data-box-id="src/app.tsx:greet:3"'), false);
});

test("a JavaScript shared helper names the components that use it", () => {
  const data = sampleJsData();
  data.js_components.shared = [
    { name: "util.ts", file: "src/util.ts", used_by: ["App", "Cli"], members: [{ id: "src/util.ts:formatName:1", name: "formatName()", used_by: ["App", "Cli"] }] },
  ];
  const html = renderOverview(data, { ...initialState(data), tab: "shared", shared: "src/util.ts" });
  assert.ok(html.includes("used by App, Cli"));
  assert.equal(/\b0: /.test(html), false);
});

test("a mixed project switches between its Python and JavaScript components", () => {
  const data = { ...samplePythonData(), js_components: sampleJsData().js_components };
  Object.assign(data.boxes, sampleJsData().boxes);
  const { root, click } = fakeRoot();
  createApp(root, data);
  assert.ok(root.innerHTML.includes("Python + JavaScript / TypeScript"));
  assert.ok(root.innerHTML.includes('data-action="select-section" data-section="js"'));
  assert.ok(root.innerHTML.includes('data-tab="group:commands"'));
  click({ "data-action": "select-section", "data-section": "js" });
  assert.ok(root.innerHTML.includes('data-tab="group:web pages"'));
  assert.equal(root.innerHTML.includes('data-tab="group:commands"'), false);
  click({ "data-action": "select-tab", "data-tab": "group:web pages" });
  assert.ok(root.innerHTML.includes('data-component="App"'));
});

test("what was not read is shown: unparsed files, a JavaScript reader failure, unreadable manifests", () => {
  const data = samplePythonData();
  data.not_read = ["broken.py: Python does not accept it"];
  data.js_error = "web: no parseable JavaScript/TypeScript files to chart";
  data.packages_unreadable = ["package.json"];
  const html = renderOverview(data);
  assert.ok(html.includes("Files Meet Your Code could not read (1):"));
  assert.ok(html.includes("broken.py: Python does not accept it"));
  assert.ok(html.includes("JavaScript / TypeScript was not charted:"));
  assert.ok(html.includes("web: no parseable JavaScript/TypeScript files to chart"));
  assert.ok(html.includes("<strong>Could not read:</strong> package.json"));
  data.components.entries_reaching_nothing = ["python setup.py"];
  data.components.not_proven = ["app.get route in web.py: an app or router made in this file"];
  const diag = renderOverview(data);
  assert.ok(diag.includes("Python: entry points that reach no charted function (1):"));
  assert.ok(diag.includes("python setup.py"));
  assert.ok(diag.includes("Python: entry points Meet Your Code could not prove (1):"));
  const clean = renderHeader({ ...samplePythonData(), skipped: [] });
  assert.equal(/Skipped|could not read|not charted/i.test(clean), false);
});

test("the packages panel says what it lists, links each package, and tags its section", () => {
  const html = renderPackages([
    ...samplePythonData().packages,
    { name: "fsevents", spec: "^2", registry: "npm", url: "https://www.npmjs.com/package/fsevents", dev: false, tags: ["optional"] },
  ]);
  assert.ok(html.includes(PACKAGES_TITLE));
  assert.equal(PACKAGES_TITLE, "Packages this project declares");
  assert.equal(/installed/i.test(html), false);
  assert.ok(html.includes('href="https://pypi.org/project/click/" target="_blank" rel="noopener noreferrer"'));
  assert.ok(html.includes('<span class="ov-tag-dev">dev</span>'));
  assert.ok(html.includes('<span class="ov-tag-reg">optional</span>'));
  assert.ok(renderPackages([], [], []).includes("No pyproject.toml, requirements.txt or package.json found."));
  assert.ok(renderPackages([], [], ["package.json"]).includes("No packages declared there."));
  assert.equal(renderPackages([], ["pyproject.toml"], []).includes("No packages declared"), false);
  const named = renderPackages([], [], ["pyproject.toml", "package.json"], ["requirements.txt: -r base.txt"]);
  assert.ok(named.includes("From pyproject.toml, package.json in the project folder only."));
  assert.ok(named.includes("Declared there but not read (1):"));
  assert.ok(named.includes("requirements.txt: -r base.txt"));
  const bare = renderPackages([{ name: "left-pad", spec: "1", registry: "npm", url: "https://www.npmjs.com/package/left-pad", dev: false }]);
  assert.equal(/undefined|null|pkg-summary/.test(bare), false, "a package with no summary shows none");
});

// The whole path a person takes: `meet-your-code DIR` prints an address, the page opens on the components,
// and a click goes component -> file -> function. Headless; no window opens.
test("meet-your-code DIR serves the overview, and a click walks component, file, function", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-overview-"));
  mkdirSync(join(dir, "pkg"));
  writeFileSync(join(dir, "pkg", "__init__.py"), "");
  writeFileSync(join(dir, "pkg", "util.py"), "def helper():\n    return 1\n");
  writeFileSync(join(dir, "run.py"), 'from pkg.util import helper\n\ndef main():\n    return helper()\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "broken.py"), "def oops(:\n");
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch();
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(await address);
    await page.locator('[data-tab="group:scripts"]').click();
    await page.locator('[data-component="run"]').click();
    await page.locator('[data-file="pkg/util.py"]').click();
    await page.locator('[data-box-id="pkg/util.py:helper:1"]').waitFor();
    assert.ok((await page.locator("header").innerText()).includes("broken.py"));
    assert.ok(err.includes("could not read broken.py"), err);
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// A React project: the mounted App is the way in, and a component nothing renders sits under no path
// found, never as a way in. Headless; no window opens.
test("meet-your-code DIR on a React project lists an unrendered component under no path found", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-react-"));
  mkdirSync(join(dir, "src"));
  writeFileSync(join(dir, "package.json"), '{"name":"demo"}');
  writeFileSync(join(dir, "src", "Experience.tsx"), "export function Experience() { return <section/>; }\n");
  writeFileSync(join(dir, "src", "Hero.tsx"), "export function Hero() { return <h1/>; }\n");
  writeFileSync(join(dir, "src", "main.tsx"), "import { createRoot } from 'react-dom/client';\nimport { Hero } from './Hero';\nfunction App() { return <Hero/>; }\ncreateRoot(document.getElementById('root')!).render(<App/>);\n");
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch();
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(await address);
    await page.locator('[data-tab="group:web pages"]').first().click();
    const ways = await page.locator("main, body").first().innerText();
    assert.ok(!ways.includes("Experience"), "Experience must not be a way in");
    await page.locator('[data-component="main"]').click();
    await page.locator('[data-file="src/Hero.tsx"]').waitFor();
    await page.goto(await address);
    await page.locator('[data-tab="no_path_found"]').first().click();
    await page.getByText("Experience", { exact: false }).first().waitFor();
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// The questions panel in a real browser: a question opens and lights the function it points at.
// Headless; no window opens.
test("meet-your-code DIR shows the questions you'll be asked, and one lights its function", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-questions-"));
  writeFileSync(join(dir, "run.py"), 'import os\n\ndef main():\n    return os.environ.get("API_KEY")\n\nif __name__ == "__main__":\n    main()\n');
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL; // the default: no model is ever called
  delete offline.ASBUILT_MODEL;
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(await address);
    await page.getByRole("complementary", { name: QUESTIONS_TITLE }).waitFor();
    await page.locator('[data-question="secrets"]').click();
    const card = page.locator('.ov-fn-card.ov-lit[data-box-id="run.py:main:3"]');
    await card.waitFor();
    assert.ok((await page.locator(".ov-answer").innerText()).includes("API_KEY"));
    assert.equal(await page.locator('select[name="style"]').count(), 0);
    const seenBrowserLessons = [];
    for (let i = 0; i < 5; i += 1) {
      await page.locator('[data-action="explain"]').click();
      await page.locator(".ov-lesson").waitFor();
      seenBrowserLessons.push(await page.locator(".ov-lesson").innerText());
    }
    assert.equal(new Set(seenBrowserLessons).size, 5, "five presses in a real browser give five distinct explanations");
    assert.ok(seenBrowserLessons[0].includes("Written by Meet Your Code"));
    await page.locator("#ov-teach-back").fill("main does not read API_KEY at all");
    await page.locator('[data-action="teach-back"]').click();
    const check = page.locator('.ov-check[data-verdict="not_checked"]');
    await check.waitFor();
    const said = await check.innerText();
    assert.ok(said.includes("can't tell whether your explanation is right"), said);
    assert.doesNotMatch(said, /got these right|Spot on|correct/i);
    // #9297: what the answer named is tied to the lines the parser found it on.
    assert.match(await check.locator(".ov-where").first().innerText(), /^lines? \d+(-\d+)? of run\.py$/);
    await page.locator('[data-action="back"]').click();
    assert.equal(await page.locator('[data-question="secrets"]').getAttribute("aria-pressed"), "false");
    await page.locator('[data-action="set-mode"][data-mode="pro"]').click();
    await page.reload();
    await page.locator('[data-mode="pro"][aria-pressed="true"]').waitFor();
    await page.locator('[data-question="secrets"]').click();
    assert.ok((await page.locator('.ov-answer[data-mode="pro"]').innerText()).includes("API_KEY"));
    assert.deepEqual(errors, []);
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// #9295 in a real browser, with no AI connected: a component opens its own lesson, the button gives five
// angles, practice is never judged, and the page has no sideways scroll on a phone or a laptop.
test("meet-your-code DIR opens a lesson for a component, offline, at phone and laptop width", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-lesson-"));
  writeFileSync(
    join(dir, "run.py"),
    'import os\n\ndef main():\n    return save(os.environ.get("OUT_DIR"))\n\ndef save(folder):\n    with open(folder, "w") as f:\n        f.write("x")\n\nif __name__ == "__main__":\n    main()\n'
  );
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL; // the default: no model is ever called
  delete offline.ASBUILT_MODEL;
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    for (const width of [375, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(await address);
      await page.locator('[data-tab="group:scripts"]').click();
      await page.locator('[data-component="run"]').click();
      const lesson = page.locator(".ov-component-lesson");
      await lesson.waitFor();
      const steps = await lesson.locator(".ov-walk-steps li").allInnerTexts();
      assert.deepEqual(steps, [
        "It starts at main(), an entry function of run, at lines 3-4 of run.py. main() reads OUT_DIR from the environment.",
        "main() calls save(), at lines 6-8 of run.py. save() writes or changes files.",
      ]);
      const seen = [];
      for (let i = 0; i < 5; i += 1) {
        await lesson.locator('[data-action="explain"]').click();
        await page.locator(".ov-lesson").waitFor();
        seen.push(await page.locator(".ov-lesson").innerText());
      }
      assert.equal(new Set(seen).size, 5, "five presses give five different explanations");
      assert.ok(seen[0].includes("Written by Meet Your Code"));
      await page.locator("#ov-teach-back").fill("main never calls save");
      await page.locator('[data-action="teach-back"]').click();
      const check = page.locator('.ov-check[data-verdict="not_checked"]');
      await check.waitFor();
      assert.doesNotMatch(await check.innerText(), /got these facts right|correct/i);
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.equal(sideways, 0, `no horizontal scroll at ${width}px`);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// #9296 in a real browser, with no AI connected: two components that share a helper show where they meet,
// each one's path there and what each call hands over; an unrelated one says no path was found.
test("meet-your-code DIR shows how two components work together, offline, at phone and laptop width", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-pair-"));
  writeFileSync(join(dir, "helper.py"), 'def save(folder: str) -> str:\n    with open(folder, "w") as f:\n        f.write("x")\n    return folder\n');
  writeFileSync(join(dir, "a.py"), 'from helper import save\n\ndef main():\n    path = "a.txt"\n    return save(path)\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "b.py"), 'from helper import save\n\ndef run():\n    kept = save("b.txt")\n    return kept\n\nif __name__ == "__main__":\n    run()\n');
  writeFileSync(join(dir, "c.py"), 'def alone():\n    return 1\n\nif __name__ == "__main__":\n    alone()\n');
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL; // the default: no model is ever called
  delete offline.ASBUILT_MODEL;
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    for (const width of [375, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(await address);
      await page.locator('[data-tab="group:scripts"]').click();
      await page.locator('[data-component="a"]').click();
      await page.locator("#ov-pair-with").selectOption("python:b");
      await page.locator('[data-action="pair"]').click();
      const lesson = page.locator(".ov-component-lesson");
      await lesson.locator("h2", { hasText: "How do a and b work together?" }).waitFor();
      const answer = await lesson.locator(".ov-answer").first().innerText();
      assert.ok(answer.includes("they meet in the shared helper file helper.py"), answer);
      assert.ok(answer.includes("a crosses in where main(), at lines 3-5 of a.py, calls save()."), answer);
      assert.ok(answer.includes("b crosses in where run(), at lines 3-5 of b.py, calls save()."), answer);
      assert.ok(answer.includes("save() is written to take folder: str and give back str."), answer);
      // Each box a claim is tied to is on the page as a card.
      for (const id of ["a.py:main:3", "b.py:run:3", "helper.py:save:1"]) {
        assert.equal(await page.locator(`.ov-fn-card[data-box-id="${id}"]`).count(), 1, id);
      }
      assert.deepEqual(await lesson.locator(".ov-walk-steps li").allInnerTexts(), [
        "It starts at main(), an entry function of a, at lines 3-5 of a.py.",
        "main() calls save(), at lines 1-4 of helper.py. save() writes or changes files.",
        "It starts at run(), an entry function of b, at lines 3-5 of b.py.",
        "run() calls save(), at lines 1-4 of helper.py. save() writes or changes files.",
      ]);
      const seen = [];
      for (let i = 0; i < 5; i += 1) {
        await lesson.locator('[data-action="explain"]').click();
        await page.locator(".ov-lesson").waitFor();
        seen.push(await page.locator(".ov-lesson").innerText());
      }
      assert.equal(new Set(seen).size, 5, "five presses give five different explanations");
      await page.locator("#ov-teach-back").fill("a hands save a folder and so does b");
      await page.locator('[data-action="teach-back"]').click();
      await page.locator('.ov-check[data-verdict="not_checked"]').waitFor();
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.equal(sideways, 0, `no horizontal scroll at ${width}px`);
      // Pro mode keeps the crossings and what passes in.
      await page.locator('[data-action="set-mode"][data-mode="pro"]').click();
      const pro = await lesson.locator('.ov-answer[data-mode="pro"]').innerText();
      assert.ok(pro.includes("main() -> save() at lines 3-5 of a.py, takes (folder: str) -> str"), pro);
      await page.locator('[data-action="set-mode"][data-mode="vibe"]').click();
      await page.locator('[data-action="back"]').click();
      await page.locator("#ov-pair-with").selectOption("python:c");
      await page.locator('[data-action="pair"]').click();
      await lesson.locator("h2", { hasText: "How do a and c work together?" }).waitFor();
      assert.ok((await lesson.locator(".ov-answer").first().innerText()).includes("Meet Your Code found no parsed path between a and c"));
      assert.equal(await lesson.locator(".ov-walk-steps").count(), 0);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

// #9326 in a real browser, with no AI connected: the page the post-merge hook opens teaches that merge first.
test("meet-your-code DIR?from&to opens on what the merge changed, at phone and laptop width", { timeout: 60_000 }, async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "myc-merge-"));
  const git = (...args) => execFileSync("git", args, { cwd: dir, env: { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" } }).toString().trim();
  const commit = (message) => (git("add", "-A"), git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message), git("rev-parse", "HEAD"));
  git("init", "-q");
  writeFileSync(join(dir, "a.py"), 'def main():\n    return 1\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "b.py"), 'def run():\n    return 2\n\nif __name__ == "__main__":\n    run()\n');
  writeFileSync(join(dir, "notes.txt"), "x\n");
  const from = commit("first");
  writeFileSync(join(dir, "a.py"), 'def main():\n    return 3\n\nif __name__ == "__main__":\n    main()\n');
  writeFileSync(join(dir, "notes.txt"), "y\n");
  const to = commit("feat: Return three from a");
  const offline = { ...process.env };
  delete offline.MEET_YOUR_CODE_MODEL;
  delete offline.ASBUILT_MODEL;
  const run = spawn("uv", ["run", "-q", "meet-your-code", dir, "--port", "0"], { stdio: ["ignore", "pipe", "pipe"], signal: t.signal, env: offline });
  let err = "";
  run.stderr.on("data", (part) => (err += part));
  const address = new Promise((resolve, reject) => {
    let out = "";
    run.stdout.on("data", (part) => {
      out += part;
      const found = out.match(/http:\/\/127\.0\.0\.1:\d+\//);
      if (found) resolve(found[0]);
    });
    run.on("exit", (code) => reject(new Error(`meet-your-code exited ${code} before printing its address: ${err}`)));
    run.on("error", reject);
  });
  address.catch(() => {});
  let browser;
  try {
    browser = await chromium.launch({ args: ["--use-mock-keychain"] });
    for (const width of [375, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      await page.goto(`${await address}?from=${from}&to=${to}`);
      const merge = page.locator(".ov-changes");
      await merge.waitFor();
      assert.deepEqual(await merge.locator(".ov-changes-commits li").allInnerTexts(), ["feat: Return three from a"]);
      assert.deepEqual(await merge.locator('[data-action="open-changed"]').evaluateAll((els) => els.map((e) => e.dataset.name)), ["a"]);
      assert.deepEqual(await merge.locator(".ov-changes-files li").allInnerTexts(), ["notes.txt"]);
      await page.locator('[data-tab="group:scripts"]').click();
      assert.equal(await page.locator('.ov-changed[data-component="a"]').count(), 1);
      assert.equal(await page.locator('.ov-changed[data-component="b"]').count(), 0);
      assert.equal(await page.locator('[data-component="b"]').count(), 1);
      await page.locator('[data-action="back"]').click();
      await merge.locator('[data-name="a"]').click();
      const lesson = page.locator(".ov-component-lesson");
      await lesson.waitFor();
      await lesson.locator('[data-action="explain"]').click();
      await page.locator(".ov-lesson").waitFor();
      assert.equal(await page.locator("#ov-teach-back").count(), 1);
      const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.equal(sideways, 0, `no horizontal scroll at ${width}px`);
      // The same page without the range is the plain overview.
      await page.goto(await address);
      await page.locator(".ov-grid").first().waitFor();
      assert.equal(await page.locator(".ov-changes, .ov-changed").count(), 0);
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    run.kill();
    await browser?.close();
    rmSync(dir, { recursive: true, force: true });
  }
});
