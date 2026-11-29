# Meet Your Code

A code-teaching and technical-ownership tool for vibe coders and solo developers building with AI agents.

When an agent writes your app, it is easy to end up with a working project you cannot explain. Meet Your Code teaches you how your own code works so you have real technical ownership and can confidently answer questions about what was built, how data moves through it, and why it is safe.

Meet Your Code gets you acquainted with code you didn't write, across three stages:

1. **Before code exists (Plan & Pseudocode view).** View and reshape your project before anything is built, as a hand-inked flowchart and plain-English pseudocode walkthrough of what each part will do. You adjust the plan with your agent, and the page in your browser redraws as the chart changes.
2. **After code exists (What got built, what does what & how it compares).** Once code exists, the chart is built directly from parsing your Python and JavaScript/TypeScript code—never an AI guess—showing components, files, functions, declared packages, and how the finished code compares with the original plan.
3. **Critical areas & security explained (Login data, keys, network, files).** Highlights critical paths—such as how login data, API keys, environment settings, user input, file writes, and external network or model requests are handled—and explains how that data moves and why the implementation is secure or where a risk exists.

### Two Modes, Learning Styles & Visual Code Review

Asking an AI in a chat window to explain your repo dumps a wall of text that isn't structured to teach—especially if you are dyslexic or learn visually. Meet Your Code teaches through **visuals, real-world analogies, and step-by-step stories** that you can tailor to how you learn:

- **Vibe Coder Mode (Plain):** For builders who want the big picture in everyday words, visuals, and analogies—what goes in, what each part reaches, what comes back, and how sensitive data is handled—without needing to read raw syntax.
- **Pro Mode (Expert):** For developers who want exact code signatures, parser-proven call and import rules, and line-level security facts beside the source code.
- **Visual Code Review (on your schedule):** Vibe coders don't know how to read a dry `git diff`, making it easy to click "Accept All" without knowing what the agent changed. Meet Your Code turns code review into a visual lesson whenever you're ready to review—showing what changed on the chart (`new`, `changed`, `dropped`), what someone would ask you about it, and teaching you about the updated parts without interrupting your building flow.

### In-Code Documentation (Leading by Example & Opt-In Code Docs)

Meet Your Code documents its own codebase thoroughly to lead by example. For solo developers, a planned opt-in feature will ask if you would like Meet Your Code's explanations written directly into your undocumented code as comments and docstrings—without ever modifying your existing comments or docstrings.

Status: the first views work today. `meet-your-code` opens a project folder as a component overview, draws a plan file as a hand-inked flowchart in your browser (redrawing each time you save), and compares a planned chart with a built one. It charts Python files and folders as well as JavaScript and TypeScript projects, marks proven work and security facts in Plain and Expert sentences, and opens a function's source code beside the chart. The interactive pseudocode planning walkthrough, deeper critical-path security tracing, and opt-in in-code docstring writing come next.

## Install and open your project (one line)

On a Mac, open Terminal and paste this line. Before pressing Return, delete
`~/path/to/your/project` at the end and drag your project's folder onto the Terminal window in
its place; that types the folder's path for you.

```
curl -LsSf https://astral.sh/uv/install.sh | sh && ~/.local/bin/uvx --from https://github.com/eriksjaastad/meet-your-code/archive/refs/heads/main.zip meet-your-code --open ~/path/to/your/project
```

The first part installs [uv](https://docs.astral.sh/uv/), the tool that runs Meet Your Code, using
uv's own installer; running it again is harmless. The second part downloads Meet Your Code (no Git needed), reads your
project on your machine, and opens its overview in your browser. Nothing is uploaded. Stop it
with Ctrl-C. If you already have uv, the second part alone is enough:

```
uvx --from https://github.com/eriksjaastad/meet-your-code/archive/refs/heads/main.zip meet-your-code --open ~/path/to/your/project
```

Without `--open` it only prints the page's address.

## Use it

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). You don't need Node: the page's
libraries are included, and package.json is only for running its tests.

```
git clone https://github.com/eriksjaastad/meet-your-code
cd meet-your-code
uv run meet-your-code --help
```

The help ends with an example plan. Save it as `plan.json`, then run:

```
uv run meet-your-code plan.json
```

Open the address it prints. Each time you save `plan.json` the page redraws. `--help` says the
rest: the defaults, what the page does when the file is broken, and the plan format.

## Compare a plan with what was built

```
uv run python -m meet_your_code.compare planned.json built.json compared.json
uv run meet-your-code compared.json
```

The chart is the built one, with each box and arrow that differs from the plan tagged "new",
"changed" (dotted) or "dropped" (faded and dashed, where the plan had it), and a legend under it.

A box you write before the code exists can be named `shop.py:load`: the file, then the function
or class. The built chart uses that same id with the line number on the end (`shop.py:load:12`),
which is how the code panel finds the lines. Compare matches the two, and the line number is
not a difference.

## Read JavaScript or TypeScript

```
uv run python -m meet_your_code.javascript path/to/project built.json
uv run meet-your-code built.json
```

This first slice reads `.js`, `.jsx`, `.ts` and `.tsx`. Each file is a box, labelled with its
relative path, and its top-level functions, classes and function-valued variables (including
component functions) are boxes inside it. Clicking one opens its source using the same
line-number IDs and code panel as Python. It never runs the project or calls a model.

Arrows labelled “imports” connect files for relative ES-module imports, including TypeScript
ESM `.js`/`.jsx` specifiers resolved to `.ts`/`.tsx` when unambiguous. Call arrows connect
unique local definitions, or exported definitions proved by named/default imports. An
extensionless import resolves only when exactly one matching source file exists. Shadowed,
reassigned or ambiguous names do not get call arrows. OUT must end in `.json`.
The pinned grammars can reject some valid syntax, including some TypeScript arrow functions
with `<` inside an object literal. In a folder chart, unreadable or unparseable files are
skipped and listed on stderr so the rest of the project still charts; if no parseable files
remain, or when charting a single broken file, the command reports an error and leaves the
previous output untouched.

Tests (`test/`, `tests/`, `__tests__/`, `*.test.*`, `*.spec.*`, `test_*`, `*_test`), dependency
and generated folders, hidden paths, symlinks and `.d.ts` declarations are skipped. External
packages are not charted. Files remain directly inside the project box in this first slice.
Directly naming a test/dependency folder or one of its files is refused too. An unrelated
ancestor above the project root, such as `/build` in `/build/repo`, does not exclude the project.
For a single file, the nearest Git checkout or otherwise the outermost enclosing `package.json`
outside `node_modules` defines that root. Without either, folder checks include all ancestors; chart
the project folder to set an explicit boundary.
Nested callbacks and methods, JSX render relationships, CommonJS, index resolution,
re-exports, configured aliases, work badges and mixed Python/JS charts are not covered yet.
JSX component functions are included, but a JSX use is not presented as a direct call.

## Read one Python file

```
uv run python -m meet_your_code.built t.py built.json
uv run meet-your-code built.json
```

The file is the outer box. Each top-level function and class is a box inside it, and an arrow
joins a box to another top-level name it calls. A parameter or a local of that name is not the
call, and a name defined twice points at the last definition. Click a
function or a class and its code opens beside the chart. The chart stays. The two stay within a laptop
width: the code takes a fixed column and the chart scales down to fit. On a narrow window the
code sits under the chart. “Only what this reaches” keeps that box, every box an arrow leads to
from it, and the file or folder around each of those, and hides the rest. Arrows are followed
outward. “Whole chart” brings the full chart back. Choosing a file or a folder starts from every
box inside it, because the arrows leave those boxes, not the folder.

A box can carry a small badge for work its own code proves, never for a box it calls.
The name is followed back to its import, and a parameter or a local of that name does not count.
`calls out` is a request, urllib.request, a socket, subprocess, or os.system.
`model` is the openai or anthropic SDK, including a client built once at the top (`client = OpenAI()`). `env` is an environment read, `input` is input(),
and `writes` is a file opened or written. A change in later behavior cannot be read from the
code, so it is not a badge. The badge sits on the box. It does not change the box's id or its arrows.
A box that calls out, reads the environment, or calls input() also gets two sentences, Plain and Expert.
Each one names a fact the parser can see in that box: the call, an environment name or a prompt when it is written there, and a URL's host. A network call is a request; it is described as sending data only when the call passes a body, and it is not called outside when the host is local. A timeout is mentioned only when that call shows one, or when leaving it out is itself the proof. A box with no such fact gets no sentence. Building the chart writes these sentences, and a model does not rewrite them.
A box can also get up to three short sentences in everyday words, from what its own code proves: what goes in, what it reaches, what comes back, and how it stops. They are shown before the security lines. Those lines stay as written, both Plain and Expert. A model does not write the everyday sentences, and a docstring is not copied into them.
The buttons above the chart, next to “Only what this reaches” and “Whole chart”, show only the boxes that carry a chosen badge, and the arrows between those boxes. Several badges means a box with any of them. Each button shows how many boxes in the current view prove that mark. The line beside them says how many boxes and arrows are hidden. When no box carries the mark, the chart says so once, in place of the drawing. All puts the full chart back. With “Only what this reaches” on as well, a box has to be in that pipeline and carry a chosen badge.

The Python files in a folder are charted the same way, including subfolders. Each subfolder is a
box inside its parent. The folder you named keeps its plain name (`shop`). The built chart writes a subfolder as
`sub/`, and a plan may name it `sub` or `sub/`. When the subfolder has the same name as the
folder, the plan uses the slash (`mysite/`) so the two boxes stay different. A file in the
folder is `load.py:load`; a nested file is `sub/util.py:name`. An arrow crosses files when an
import proves the call: `from other import load` then `load()`, `import other` then
`other.load()`, and `from pkg import mod` or `from . import mod` then `mod.f()`. A name keeps
that arrow only when one import binds it (importing that same module again does not remove it;
`import *` does). On the target side, the called name must be bound once in its file, as that
definition (`@overload` stubs do not count as a second definition). For `from pkg import mod`
then `mod.f()`, a name bound in `pkg/__init__.py` (or shadowed by `import *` there) is treated
as that object rather than the submodule, unless `pkg/__init__.py` binds it to the submodule
itself. Anything else is not an arrow. Directories named tests, venv,
env, node_modules, build, dist, or site-packages are named when skipped. __pycache__ and
hidden directories are skipped quietly. Test files (`test_*.py`, `*_test.py`) are left out of a
folder chart and refused when named directly, as JavaScript and TypeScript test files are.

```
uv run python -m meet_your_code.built . built.json
uv run meet-your-code built.json
```

When a function's only step is to call one other function and return that result, the same line
appears every time: "This function calls one other function and returns whatever that returns."

A second kind of note can be written by a model. It is labeled "model", and it is separate from
the line above. Nothing is sent unless you opt in. Either setting sends each function and each class.

With a Claude subscription, `MEET_YOUR_CODE_MODEL=claude` uses the Claude program already signed in on
this machine. There is no per-call charge.

```
MEET_YOUR_CODE_MODEL=claude uv run python -m meet_your_code.notes built.json noted.json
```

`MEET_YOUR_CODE_MODEL=1` sends each function and class to OpenRouter and may cost money. The key is
the environment variable `OPENROUTER_API_KEY` (Meet Your Code never stores it). The model is
`x-ai/grok-4.7`.

```
MEET_YOUR_CODE_MODEL=1 uv run python -m meet_your_code.notes built.json noted.json
uv run meet-your-code noted.json
```

Any other value, or leaving it unset, does not call out and adds no model notes. The setting's old name, `ASBUILT_MODEL`, still works when `MEET_YOUR_CODE_MODEL` is unset. A reply that
is not the notes asked for is thrown away and the output file is left unchanged. The model
cannot add boxes. A function or class nested inside another is not its own box yet.

## Open a project folder (component overview)

Point `meet-your-code` at a project folder instead of a plan file to open the component overview. As
with a plan, it prints the page's address and serves it on this machine until Ctrl-C:

```
uv run meet-your-code path/to/project
```

- **Components, then files, then functions.** Entry points are grouped by kind (commands, web
  pages, scripts, other) and traced through proven calls. The page opens on the groups; click
  one to see its components, a component to see its files,
  and a file to see that component's functions in it. Code two or more components reach is
  under **Shared helpers**; definitions with no proven path from an entry point are listed as
  such, which does not mean they never run.
- **Python and JavaScript/TypeScript together.** A folder with both shows each language's
  components; if the JavaScript/TypeScript half cannot be charted, the page and stderr say why.
- **Nothing hidden.** Files that could not be parsed, skipped folders, entry points that reach no
  charted function or could not be proven, and manifests that could not be read are listed on
  the page and on stderr. Test files are not charted.
- **Packages this project declares.** Direct dependencies from the `pyproject.toml`
  (`[project]`, `[dependency-groups]` and Poetry's tables), `requirements.txt` and
  `package.json` (including optional and peer dependencies) in the project's own folder, each
  tagged with where it was declared, with a link to PyPI or npm when it comes from one. The
  panel names the files it read and anything in them it did not read (an `-r` include,
  workspaces). This is what the manifests declare, not what is installed.
- **JSON.** Print the overview payload or the package list:

```
uv run python -m meet_your_code.overview path/to/project
uv run python -m meet_your_code.packages path/to/project
```

## Browser-only static page (zero install for testers, zero upload)

Build a self-contained static folder where someone can open the page in their browser, choose a
project folder from their computer, and read its component overview and five teaching questions
inside that browser tab—with no Python install, no server execution, and no project data leaving
their machine. Once the page says it is ready, it works with Wi-Fi off, which anyone can check.

```
uv run python -m meet_your_code.browser dist/browser-site
```

Every WebAssembly and Pyodide runtime file written to `dist/browser-site/runtime/` is checked
against its pinned SHA-256 digest before being saved. Pass `--runtime-dir PATH` to copy those
runtime files from a local folder offline.

Serve the folder from any static web server; opening `index.html` straight from disk does not work,
because browsers refuse to start the page's background worker from a file. To try it locally:

```
python3 -m http.server --directory dist/browser-site 8000
```

The same site has `repo.html` for public GitHub repositories: type `owner/name`, and the visitor's
browser downloads the repository straight from GitHub (`api.github.com` for the file list,
`raw.githubusercontent.com` for the files) and charts it in the tab. No server of ours is involved.
`repo.html?repo=owner/name` is a link anyone can open to see that chart. GitHub allows 60 lookups an
hour per network without signing in, and a chart uses two.

What the browser version cannot read: git history (there is no `git` in a browser tab) and package
descriptions (they come from installed packages, which are skipped). The page says so. Python is
parsed with Pyodide's tree-sitter 0.23.2 and tree-sitter-python 0.23.4, and JavaScript/TypeScript
with web-tree-sitter 0.25.3 and the same grammar versions the command line pins.

The page's Content-Security-Policy limits the page itself to its own address. A browser does not
apply that `<meta>` policy to the background worker that reads the project; the promise that nothing
leaves the tab rests on the worker's code, which sends nothing, and on the test that charts a
project offline and checks that no request is made. A host can add the same policy as a header for
`browser_worker.js`.
